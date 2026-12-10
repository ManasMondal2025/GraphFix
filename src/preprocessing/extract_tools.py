"""
extract_tools.py
----------------
Tool handling for MyFixit records.

Provides utilities to:
- Summarise per-step tool coverage
- Compare toolbox vs. step-extracted tools
"""

import logging
from typing import List, Dict

import pandas as pd

logger = logging.getLogger(__name__)


def tools_coverage_stats(df: pd.DataFrame) -> Dict:
    """
    Return a summary of tool coverage across the step-level DataFrame.
    """
    total_steps = len(df)

    # Steps with at least one tool extracted
    has_tool = df["tools_extracted"].apply(lambda t: len(t) > 0 if isinstance(t, list) else bool(t))
    steps_with_tools = int(has_tool.sum())

    # Total unique tool names across all steps
    all_tools = []
    for tools in df["tools_extracted"]:
        if isinstance(tools, list):
            all_tools.extend([t.lower() for t in tools])
        elif isinstance(tools, str) and tools:
            all_tools.extend([t.strip().lower() for t in tools.split(";")])

    unique_tools = set(all_tools)

    # Toolbox coverage
    has_toolbox = df["toolbox"].apply(lambda t: len(t) > 0 if isinstance(t, list) else bool(t))
    steps_with_toolbox_info = int(has_toolbox.sum())

    return {
        "total_steps": total_steps,
        "steps_with_extracted_tools": steps_with_tools,
        "steps_without_tools": total_steps - steps_with_tools,
        "unique_tool_names": len(unique_tools),
        "steps_with_toolbox_info": steps_with_toolbox_info,
    }


def list_all_tools(df: pd.DataFrame) -> List[str]:
    """Return a sorted list of all unique tool names across the dataset."""
    all_tools = set()
    for tools in df["tools_extracted"]:
        if isinstance(tools, list):
            for t in tools:
                if t:
                    all_tools.add(t.lower())
    return sorted(all_tools)

