"""The triage library. Knows IFC, checkers and exports; knows no HTTP and no sessions.

Modules in the order of a run:

1. `elements`    which elements are checked, and a compact summary of each
2. `properties`  how a property is read, which values are valid, how it is written
3. `checkers`    the checker plugins (rules, local ML, LLM) behind one interface
4. `triage`      runs the checkers of a profile and applies the threshold rule
5. `geometry`    GLB scene for the viewer, one node per GlobalId
6. `corrections` writes the accepted decisions into a copy of the IFC
7. `bcf_export`, `changelog`  the reports
"""
