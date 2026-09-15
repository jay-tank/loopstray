"""loopstray - detect LangChain AgentExecutor construction sites with no
wall-clock or iteration ceiling."""

from .scanner import scan_file, scan_source, Finding, LS001, LS002

__all__ = ["scan_file", "scan_source", "Finding", "LS001", "LS002"]

__version__ = "0.1.0"
