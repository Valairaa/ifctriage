import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

import { t } from "@/i18n/messages";

export type ViewMode = "element" | "context" | "all";
export type ElementState = "wrong" | "unknown" | "done";

const COLORS: Record<ElementState | "neutral", number> = {
  wrong: 0xd64545,
  unknown: 0xf0a030,
  done: 0x3aa35b,
  neutral: 0xc8c8c4,
};

interface Props {
  sceneUrl: string;
  selectedGuid: string | null;
  /** Elements a bulk decision would change along with the selected one. */
  highlighted: Set<string>;
  states: Map<string, ElementState>;
  mode: ViewMode;
  onPick: (guid: string) => void;
}

interface Viewer {
  renderer: THREE.WebGLRenderer;
  camera: THREE.PerspectiveCamera;
  controls: OrbitControls;
  meshes: Map<string, THREE.Mesh>;
  root: THREE.Object3D | null;
}

/** three.js viewer: one mesh per element, named by its IFC GlobalId. */
export function ModelViewer({
  sceneUrl,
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
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setClearColor(0xf4f4f2);
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.add(new THREE.HemisphereLight(0xffffff, 0x888888, 2.2));
    const sun = new THREE.DirectionalLight(0xffffff, 1.2);
    sun.position.set(30, 50, 20);
    scene.add(sun);

    const camera = new THREE.PerspectiveCamera(45, 1, 0.05, 5000);
    camera.position.set(20, 15, 20);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;

    const viewer: Viewer = {
      renderer,
      camera,
      controls,
      meshes: new Map(),
      root: null,
    };
    viewerRef.current = viewer;

    const resize = () => {
      const { clientWidth: w, clientHeight: h } = container;
      renderer.setSize(w, h);
      camera.aspect = w / Math.max(h, 1);
      camera.updateProjectionMatrix();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(container);
    resize();

    let frame = 0;
    const animate = () => {
      controls.update();
      renderer.render(scene, camera);
      frame = requestAnimationFrame(animate);
    };
    animate();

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
      raycaster.setFromCamera(pointer, camera);
      // Only elements with findings can be picked; ghosted context is
      // click-through. Back faces are skipped, so an element the camera sits
      // inside does not swallow every click.
      const pickable = [...viewer.meshes.values()].filter(
        (m) => m.visible && statesRef.current.has(guidOf(m)),
      );
      const hit = raycaster
        .intersectObjects(pickable, false)
        .find((h) => isFrontFace(h, raycaster.ray.direction));
      if (hit) onPickRef.current(guidOf(hit.object));
    };
    renderer.domElement.addEventListener("pointerdown", onDown);
    renderer.domElement.addEventListener("pointerup", onUp);

    setLoading(true);
    setFailed(false);
    new GLTFLoader().load(
      sceneUrl,
      (gltf) => {
      viewer.root = gltf.scene;
      gltf.scene.traverse((object) => {
        if (object instanceof THREE.Mesh) {
          // Own material per element, so each can be coloured on its own.
          object.material = new THREE.MeshStandardMaterial({
            color: COLORS.neutral,
            roughness: 0.9,
            side: THREE.DoubleSide,
          });
          viewer.meshes.set(guidOf(object), object);
        }
      });
      scene.add(gltf.scene);
      fitCamera(viewer, new THREE.Box3().setFromObject(gltf.scene));
      setLoading(false);
      },
      undefined,
      () => {
        setLoading(false);
        setFailed(true);
      },
    );

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      controls.dispose();
      viewer.meshes.forEach((mesh) => {
        mesh.geometry.dispose();
        (mesh.material as THREE.Material).dispose();
      });
      renderer.dispose();
      container.removeChild(renderer.domElement);
      viewerRef.current = null;
    };
  }, [sceneUrl]);

  // Colour, isolate or ghost the elements. Similar elements (what a bulk
  // decision would change) stand out from the rest.
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || loading) return;
    viewer.meshes.forEach((mesh, guid) => {
      const material = mesh.material as THREE.MeshStandardMaterial;
      const state = states.get(guid);
      if (guid === selectedGuid) {
        style(material, COLORS[state ?? "wrong"], 1);
        mesh.visible = true;
        mesh.renderOrder = 2;
        return;
      }
      const similar = highlighted.has(guid);
      mesh.renderOrder = similar ? 1 : 0;
      // "context" falls back to "all" until neighbours are computed.
      mesh.visible = mode !== "element" || selectedGuid === null;
      if (similar) style(material, COLORS[state ?? "wrong"], 0.65);
      else if (state) style(material, COLORS[state], selectedGuid ? 0.2 : 0.9);
      else style(material, COLORS.neutral, selectedGuid ? 0.08 : 1);
    });
  }, [selectedGuid, highlighted, states, mode, loading]);

  // Move the camera only when the selection or the mode changes, not after
  // every decision, so a view the person has orbited to stays put.
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || loading) return;
    const selected = selectedGuid ? viewer.meshes.get(selectedGuid) : undefined;
    if (selected) {
      // Element mode zooms in; the other modes keep the whole model in view.
      const model = viewer.root
        ? new THREE.Box3().setFromObject(viewer.root)
        : new THREE.Box3();
      const modelSize = model.isEmpty()
        ? 0
        : model.getSize(new THREE.Vector3()).length();
      const minDistance =
        mode === "element" ? MIN_DISTANCE : Math.max(MIN_DISTANCE, modelSize);
      fitCamera(viewer, new THREE.Box3().setFromObject(selected), minDistance);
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

function guidOf(object: THREE.Object3D): string {
  return (object.userData.name as string | undefined) ?? object.name;
}

function isFrontFace(hit: THREE.Intersection, direction: THREE.Vector3) {
  if (!hit.face) return true;
  const normal = hit.face.normal.clone().transformDirection(hit.object.matrixWorld);
  return normal.dot(direction) < 0;
}

// Minimum camera distance (m) when zooming to a small element.
const MIN_DISTANCE = 6;

function style(
  material: THREE.MeshStandardMaterial,
  color: number,
  opacity: number,
) {
  material.color.setHex(color);
  material.opacity = opacity;
  material.transparent = opacity < 1;
  material.depthWrite = opacity >= 1;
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
    .addScaledVector(direction, Math.max(size * 2, minDistance));
  viewer.camera.updateProjectionMatrix();
}
