import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

import { t } from "@/i18n/messages";
import { api } from "@/lib/api";

export type ViewMode = "element" | "context" | "all";
export type ElementState = "wrong" | "unknown" | "done";

const COLORS: Record<ElementState | "neutral", number> = {
  wrong: 0xd64545,
  unknown: 0xf0a030,
  done: 0x3aa35b,
  neutral: 0xc8c8c4,
};

/** Margin (m) of the box around the selected element in "context" mode. */
export const CONTEXT_MARGIN = 1.5;
// Minimum camera distance (m) when zooming to a small element.
const MIN_DISTANCE = 6;
// From here on, a model is "large": lower resolution while orbiting.
const LARGE_ELEMENTS = 2000;
const LARGE_TRIANGLES = 1_500_000;

interface Props {
  sessionId: string;
  selectedGuid: string | null;
  /** Elements a bulk decision would change along with the selected one. */
  highlighted: Set<string>;
  states: Map<string, ElementState>;
  mode: ViewMode;
  onPick: (guid: string) => void;
}

/**
 * All elements live in two `BatchedMesh`es (one draw call each) instead of one
 * mesh per element: `solid` for what is in focus, `ghost` (transparent) for the
 * rest. Each element has one instance in both; visibility and colour decide
 * where it shows. The scene is only rendered when something changed.
 */
interface Viewer {
  renderer: THREE.WebGLRenderer;
  camera: THREE.PerspectiveCamera;
  controls: OrbitControls;
  scene: THREE.Scene;
  request: () => void;
  solid: THREE.BatchedMesh | null;
  ghost: THREE.BatchedMesh | null;
  /** GlobalId -> instance ids (same ids in both batches). */
  instances: Map<string, number[]>;
  /** Instance id -> GlobalId. */
  guids: string[];
  boxes: Map<string, THREE.Box3>;
  modelBox: THREE.Box3;
  contextBox: THREE.Box3Helper | null;
  planes: THREE.Plane[];
}

type Role = { batch: "solid" | "ghost"; color: number; alpha: number } | null;

/** three.js viewer for the GLB of a check (node name = IFC GlobalId). */
export function ModelViewer({
  sessionId,
  selectedGuid,
  highlighted,
  states,
  mode,
  onPick,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<Viewer | null>(null);
  const onPickRef = useRef(onPick);
  const statesRef = useRef(states);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    onPickRef.current = onPick;
    statesRef.current = states;
  }, [onPick, states]);

  // Set up renderer, scene and controls once per scene URL.
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setClearColor(viewerBackground());
    renderer.localClippingEnabled = true;
    container.appendChild(renderer.domElement);
    let pixelRatio = Math.min(window.devicePixelRatio, 2);
    renderer.setPixelRatio(pixelRatio);

    const scene = new THREE.Scene();
    scene.add(new THREE.HemisphereLight(0xffffff, 0x888888, 2.2));
    const sun = new THREE.DirectionalLight(0xffffff, 1.2);
    sun.position.set(30, 50, 20);
    scene.add(sun);

    const camera = new THREE.PerspectiveCamera(45, 1, 0.05, 5000);
    camera.position.set(20, 15, 20);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;

    // Render on demand: only after a change, and while damping settles.
    let frame = 0;
    const request = () => {
      if (!frame) frame = requestAnimationFrame(tick);
    };
    const tick = () => {
      frame = 0;
      controls.update(); // fires "change" (-> request) while still moving
      renderer.render(scene, camera);
    };
    controls.addEventListener("change", request);

    // Light or dark, as the page: follow a change of the system setting.
    const scheme = window.matchMedia("(prefers-color-scheme: dark)");
    const onScheme = () => {
      renderer.setClearColor(viewerBackground());
      request();
    };
    scheme.addEventListener("change", onScheme);

    const viewer: Viewer = {
      renderer,
      camera,
      controls,
      scene,
      request,
      solid: null,
      ghost: null,
      instances: new Map(),
      guids: [],
      boxes: new Map(),
      modelBox: new THREE.Box3(),
      contextBox: null,
      planes: [],
    };
    viewerRef.current = viewer;

    // Large models: full resolution at rest, lower while orbiting.
    let large = false;
    controls.addEventListener("start", () => {
      if (large) renderer.setPixelRatio(1);
    });
    controls.addEventListener("end", () => {
      if (large) {
        renderer.setPixelRatio(pixelRatio);
        request();
      }
    });

    const resize = () => {
      const { clientWidth: w, clientHeight: h } = container;
      renderer.setSize(w, h);
      camera.aspect = w / Math.max(h, 1);
      camera.updateProjectionMatrix();
      request();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(container);
    resize();

    // Click (not drag) picks the element under the pointer.
    const raycaster = new THREE.Raycaster();
    let down: { x: number; y: number } | null = null;
    const onDown = (e: PointerEvent) => (down = { x: e.clientX, y: e.clientY });
    const onUp = (e: PointerEvent) => {
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return;
      const rect = renderer.domElement.getBoundingClientRect();
      const pointer = new THREE.Vector2(
        ((e.clientX - rect.left) / rect.width) * 2 - 1,
        -((e.clientY - rect.top) / rect.height) * 2 + 1,
      );
      const guid = pickAt(viewer, raycaster, pointer, statesRef.current);
      if (guid) onPickRef.current(guid);
    };
    renderer.domElement.addEventListener("pointerdown", onDown);
    renderer.domElement.addEventListener("pointerup", onUp);

    let disposed = false;
    setLoading(true);
    setFailed(false);
    const failed = () => {
      setLoading(false);
      setFailed(true);
    };
    // Through the API client: from the server, or from Python in the browser.
    api.scene(sessionId).then((data) => {
      if (disposed) return;
      new GLTFLoader().parse(data, "", (gltf) => {
        if (disposed) return;
        const stats = buildBatches(viewer, gltf.scene);
        large =
          stats.elements > LARGE_ELEMENTS || stats.triangles > LARGE_TRIANGLES;
        if (large) {
          pixelRatio = Math.min(window.devicePixelRatio, 1.25);
          renderer.setPixelRatio(pixelRatio);
        }
        fitCamera(viewer, viewer.modelBox);
        setLoading(false);
        request();
      }, failed);
    }, failed);

    return () => {
      disposed = true;
      scheme.removeEventListener("change", onScheme);
      cancelAnimationFrame(frame);
      observer.disconnect();
      controls.dispose();
      for (const batch of [viewer.solid, viewer.ghost]) {
        if (!batch) continue;
        batch.dispose();
        (batch.material as THREE.Material).dispose();
      }
      viewer.contextBox?.dispose();
      renderer.dispose();
      container.removeChild(renderer.domElement);
      viewerRef.current = null;
    };
  }, [sessionId]);

  // Who shows where: the selection solid in its status colour, similar
  // elements solid too, the rest ghosted (or hidden outside the context box).
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || loading || !viewer.solid || !viewer.ghost) return;
    const context =
      mode === "context" && selectedGuid
        ? contextBox(viewer.boxes.get(selectedGuid))
        : null;
    setClipping(viewer, context);

    const colour = new THREE.Vector4();
    const c = new THREE.Color();
    viewer.instances.forEach((ids, guid) => {
      const box = viewer.boxes.get(guid);
      const role = roleOf(guid, {
        selectedGuid,
        similar: highlighted.has(guid),
        state: states.get(guid),
        mode,
        inContext: context !== null && box !== undefined && context.intersectsBox(box),
      });
      for (const id of ids) {
        viewer.solid!.setVisibleAt(id, role?.batch === "solid");
        viewer.ghost!.setVisibleAt(id, role?.batch === "ghost");
        if (!role) continue;
        c.setHex(role.color);
        colour.set(c.r, c.g, c.b, role.alpha);
        (role.batch === "solid" ? viewer.solid! : viewer.ghost!).setColorAt(
          id,
          colour,
        );
      }
    });
    viewer.request();
  }, [selectedGuid, highlighted, states, mode, loading]);

  // Move the camera only when the selection or the mode changes, not after
  // every decision, so a view the person has orbited to stays put.
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || loading) return;
    const box = selectedGuid ? viewer.boxes.get(selectedGuid) : undefined;
    if (!box) return;
    if (mode === "context") fitCamera(viewer, contextBox(box)!);
    else if (mode === "element") fitCamera(viewer, box);
    else {
      const size = viewer.modelBox.isEmpty()
        ? 0
        : viewer.modelBox.getSize(new THREE.Vector3()).length();
      fitCamera(viewer, box, Math.max(MIN_DISTANCE, size));
    }
  }, [selectedGuid, mode, loading]);

  return (
    <div className="viewer" ref={containerRef}>
      {loading && <div className="viewer-overlay">{t.viewer.loading}</div>}
      {failed && (
        <div className="viewer-overlay error">{t.viewer.failed}</div>
      )}
    </div>
  );
}

/** Copy every element of the glTF into the two batches, in world coordinates. */
function buildBatches(
  viewer: Viewer,
  root: THREE.Object3D,
): { elements: number; triangles: number } {
  root.updateMatrixWorld(true);
  const parts: { guid: string; geometry: THREE.BufferGeometry }[] = [];
  let vertices = 0;
  let indices = 0;
  root.traverse((object) => {
    if (!(object instanceof THREE.Mesh)) return;
    const geometry = uniform(object.geometry, object.matrixWorld);
    object.geometry.dispose();
    if (!geometry) return;
    parts.push({ guid: guidOf(object), geometry });
    vertices += geometry.getAttribute("position").count;
    indices += geometry.index!.count;
  });
  if (parts.length === 0) return { elements: 0, triangles: 0 };

  const make = (material: THREE.Material) => {
    const batch = new THREE.BatchedMesh(parts.length, vertices, indices, material);
    // GPU culling is cheaper than per-object CPU work on large models, and
    // without sorting the draw list is only rebuilt when visibility changes.
    batch.perObjectFrustumCulled = false;
    batch.sortObjects = false;
    return batch;
  };
  const solid = make(
    new THREE.MeshStandardMaterial({ roughness: 0.9, side: THREE.DoubleSide }),
  );
  const ghost = make(
    new THREE.MeshStandardMaterial({
      roughness: 0.9,
      side: THREE.DoubleSide,
      transparent: true,
      depthWrite: false,
    }),
  );
  ghost.renderOrder = 1;

  for (const { guid, geometry } of parts) {
    const id = solid.addInstance(solid.addGeometry(geometry));
    ghost.addInstance(ghost.addGeometry(geometry));
    geometry.computeBoundingBox();
    const box = viewer.boxes.get(guid);
    if (box) box.union(geometry.boundingBox!);
    else viewer.boxes.set(guid, geometry.boundingBox!.clone());
    viewer.modelBox.union(geometry.boundingBox!);
    const ids = viewer.instances.get(guid);
    if (ids) ids.push(id);
    else viewer.instances.set(guid, [id]);
    viewer.guids[id] = guid;
    geometry.dispose(); // the batches keep their own copy
  }
  viewer.solid = solid;
  viewer.ghost = ghost;
  viewer.scene.add(solid, ghost);
  return { elements: viewer.instances.size, triangles: indices / 3 };
}

/** A copy in world coordinates with exactly position, normal and an index. */
function uniform(
  source: THREE.BufferGeometry,
  matrix: THREE.Matrix4,
): THREE.BufferGeometry | null {
  const position = source.getAttribute("position");
  if (!position || position.count === 0) return null;
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", position.clone());
  const normal = source.getAttribute("normal");
  if (normal) geometry.setAttribute("normal", normal.clone());
  else geometry.computeVertexNormals();
  if (source.index) geometry.setIndex(source.index.clone());
  else
    geometry.setIndex(
      Array.from({ length: position.count }, (_, i) => i),
    );
  geometry.applyMatrix4(matrix);
  return geometry;
}

/** The page's viewer background (CSS variable, differs in dark mode). */
function viewerBackground(): THREE.Color {
  const css = getComputedStyle(document.documentElement)
    .getPropertyValue("--viewer-bg")
    .trim();
  return new THREE.Color(css || "#f4f4f2");
}

function roleOf(
  guid: string,
  view: {
    selectedGuid: string | null;
    similar: boolean;
    state: ElementState | undefined;
    mode: ViewMode;
    inContext: boolean;
  },
): Role {
  const { selectedGuid, similar, state, mode, inContext } = view;
  if (guid === selectedGuid)
    return { batch: "solid", color: COLORS[state ?? "wrong"], alpha: 1 };
  if (selectedGuid === null)
    return { batch: "solid", color: COLORS[state ?? "neutral"], alpha: 1 };
  if (mode === "element") return null;
  if (mode === "context" && !inContext) return null;
  // Similar elements: solid but lighter, so the selection stands out.
  if (similar)
    return { batch: "solid", color: lighter(COLORS[state ?? "wrong"]), alpha: 1 };
  // The surroundings are what "context" is about: show them more clearly.
  const strength = mode === "context" ? 2 : 1;
  return state
    ? { batch: "ghost", color: COLORS[state], alpha: 0.2 * strength }
    : { batch: "ghost", color: COLORS.neutral, alpha: 0.1 * strength };
}

function lighter(color: number): number {
  return new THREE.Color(color).lerp(new THREE.Color(0xffffff), 0.55).getHex();
}

/** The selected element's box plus `CONTEXT_MARGIN` on every side. */
function contextBox(box: THREE.Box3 | undefined): THREE.Box3 | null {
  return box ? box.clone().expandByScalar(CONTEXT_MARGIN) : null;
}

/** Cut everything at the context box and outline it; `null` removes both. */
function setClipping(viewer: Viewer, box: THREE.Box3 | null) {
  if (viewer.contextBox) {
    viewer.scene.remove(viewer.contextBox);
    viewer.contextBox.dispose();
    viewer.contextBox = null;
  }
  viewer.planes = box
    ? [
        new THREE.Plane(new THREE.Vector3(1, 0, 0), -box.min.x),
        new THREE.Plane(new THREE.Vector3(-1, 0, 0), box.max.x),
        new THREE.Plane(new THREE.Vector3(0, 1, 0), -box.min.y),
        new THREE.Plane(new THREE.Vector3(0, -1, 0), box.max.y),
        new THREE.Plane(new THREE.Vector3(0, 0, 1), -box.min.z),
        new THREE.Plane(new THREE.Vector3(0, 0, -1), box.max.z),
      ]
    : [];
  for (const batch of [viewer.solid, viewer.ghost]) {
    if (batch) (batch.material as THREE.Material).clippingPlanes = viewer.planes;
  }
  if (box) {
    viewer.contextBox = new THREE.Box3Helper(box, 0x8a8a84);
    viewer.scene.add(viewer.contextBox);
  }
}

/** The element with findings under the pointer, skipping back faces and clipped parts. */
function pickAt(
  viewer: Viewer,
  raycaster: THREE.Raycaster,
  pointer: THREE.Vector2,
  states: Map<string, ElementState>,
): string | null {
  if (!viewer.solid || !viewer.ghost) return null;
  raycaster.setFromCamera(pointer, viewer.camera);
  const hits = raycaster
    .intersectObjects([viewer.solid, viewer.ghost], false)
    .sort((a, b) => a.distance - b.distance);
  for (const hit of hits) {
    const guid = hit.batchId === undefined ? undefined : viewer.guids[hit.batchId];
    if (!guid || !states.has(guid)) continue; // only elements with findings
    if (!isFrontFace(hit, raycaster.ray.direction)) continue;
    if (viewer.planes.some((plane) => plane.distanceToPoint(hit.point) < 0)) continue;
    return guid;
  }
  return null;
}

function guidOf(object: THREE.Object3D): string {
  return (object.userData.name as string | undefined) ?? object.name;
}

function isFrontFace(hit: THREE.Intersection, direction: THREE.Vector3) {
  if (!hit.face) return true;
  return hit.face.normal.dot(direction) < 0; // geometry is in world coordinates
}

/** Aim at `box`; stay at least `minDistance` away (e.g. to keep the model in view). */
function fitCamera(viewer: Viewer, box: THREE.Box3, minDistance = MIN_DISTANCE) {
  if (box.isEmpty()) return;
  const centre = box.getCenter(new THREE.Vector3());
  const size = Math.max(box.getSize(new THREE.Vector3()).length(), 1);
  const direction = viewer.camera.position
    .clone()
    .sub(viewer.controls.target)
    .normalize();
  viewer.controls.target.copy(centre);
  viewer.camera.position
    .copy(centre)
    .addScaledVector(direction, Math.max(size * 1.6, minDistance));
  viewer.camera.updateProjectionMatrix();
  viewer.controls.update();
  viewer.request();
}
