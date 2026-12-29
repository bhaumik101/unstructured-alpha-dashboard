"""The crash stage as a Streamlit component. A page file can't declare one: Streamlit runs pages
without a module, and declare_component needs the caller's."""

from pathlib import Path

import streamlit.components.v1 as components

stage = components.declare_component("crash_stage", path=str(Path(__file__).resolve().parent.parent / "components" / "crash"))
