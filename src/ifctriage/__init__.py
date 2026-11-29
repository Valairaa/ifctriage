"""IfcTriage: review only what's wrong in an IFC model, fix it, export IFC + BCF.

`ifctriage.core` is a plain library (no HTTP, no sessions) so it can be embedded in
other hosts such as bimvibe. `ifctriage.server` is the local web app around it.
"""

__version__ = "0.1.0"
