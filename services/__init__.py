"""Application services: the one layer the screens use to read and change data.

Screens (``views``) call these functions and never import ``core.storage``.
Every function here is plain Python without NiceGUI, so the behaviour behind
each screen can be tested on its own, and the services can be called from a
worker thread (they do no UI work).
"""
