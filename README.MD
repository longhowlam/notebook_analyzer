# Jupyter Notebook Messiness Analyzer

A CLI tool that measures the "messiness" of a Jupyter Notebook by analyzing it as a dependency graph. It helps identify complex logic, high coupling, and circular dependencies that might make your notebook difficult to maintain or unreliable on a fresh run.

## Features

- **AST-based Parsing**: Uses Python's `ast` module for accurate variable and dependency extraction.
- **CLI Interface**: Run directly from your terminal.
- **Messiness Scoring**: A 0-100 score based on multiple network metrics.
- **Circular Dependency Detection**: Identifies cycles that could cause "out-of-order" execution issues.
- **Graph Visualization**: Optional dependency graph plot using `matplotlib`.
- **WSL/Headless Support**: Automatically detects headless environments and falls back to saving a PNG file.

## Installation

Ensure you have the required dependencies:

```bash
pip install networkx numpy matplotlib
```

## Usage

Simply pass the path to your `.ipynb` file:

```bash
python notebook_analyzer_.py my_notebook.ipynb
```

### Options

- `--plot`: Generate a dependency graph visualization.
- `--output path/to/graph.png`: Save the graph to a specific file (automatically used in headless environments).

## Example Output

Running the analyzer on a "messy" notebook:

```text
$ python notebook_analyzer_.py messy_nb.ipynb

============================================================
📊 NOTEBOOK HEALTH REPORT
============================================================

🟠 MESSY  Score: 59.4/100
Significant refactoring needed

------------------------------------------------------------
MESSINESS BREAKDOWN
------------------------------------------------------------
  ✗ Coupling (Interdependence)          ██████████ 100.0
  ✓ Chain Depth (Flow complexity)       ░░░░░░░░░░   0.0
  ✗ Bottlenecks (High in-degree)        ██████░░░░  66.7
  ⚠ God Cells (High out-degree)         █████░░░░░  50.0
  ✗ Circular Dependencies               ██████████ 100.0
  ✓ Isolated Cells                      █░░░░░░░░░  11.1

🚨 CIRCULAR DEPENDENCIES
------------------------------------------------------------
  Cycle 1: God Cell -> [Cell 2] res1 = shared_val * 10 -> Cycle Part 1 -> Cycle Part 2 -> Cycle Part 3 -> [Cell 7] final_output = shared_val + loop_va... -> (back to start)
  Cycle 2: God Cell -> [Cell 3] res2 = shared_val / 2 -> [Cell 7] final_output = shared_val + loop_va... -> (back to start)
  Cycle 3: God Cell -> [Cell 7] final_output = shared_val + loop_va... -> (back to start)
  Cycle 4: Cycle Part 1 -> Cycle Part 2 -> Cycle Part 3 -> (back to start)

💡 RECOMMENDATIONS
------------------------------------------------------------
  🚨 4 circular dependency detected: notebook may fail on fresh run

============================================================
METRICS: Cells: 9 | Edges: 11 | Density: 0.153
TOP HUB: God Cell
============================================================
```

## Metrics Explained

The "Messiness Score" is a weighted average of the following metrics:

### 1. Coupling (Interdependence)
*   **What it is:** The density of the dependency graph.
*   **Significance:** High density means cells are too tightly linked. If you change one cell, many others might break. Ideally, cells should be modular.

### 2. Chain Depth (Flow Complexity)
*   **What it is:** The length of the longest path in the Directed Acyclic Graph (DAG).
*   **Significance:** A very long chain means the logic is extremely linear and deep, making it harder to hold the entire flow in your head.

### 3. Bottlenecks (High In-degree)
*   **What it is:** Cells that depend on a large number of other cells.
*   **Significance:** These cells are "fragile" because they rely on many upstream states. They are often good candidates for refactoring or splitting.

### 4. God Cells (High Out-degree)
*   **What it is:** Cells that feed data into many other cells.
*   **Significance:** These are "hubs". While often necessary (like an initial data loading cell), having too many "God Cells" can indicate a lack of modularity. Consider moving shared logic into functions.

### 5. Circular Dependencies
*   **What it is:** Cycles where Cell A depends on B, and B (eventually) depends on A.
*   **Significance:** This is a major red flag in notebooks. It usually means the notebook was executed out-of-order, and it will likely fail or produce different results on a fresh "Run All".

### 6. Isolated Cells
*   **What it is:** Cells that neither define variables used by others nor use variables defined by others.
*   **Significance:** High numbers of isolated cells often indicate "junk" code, temporary tests, or comments that could be cleaned up.

## Cell Naming

If a cell does not have a `title` in its metadata, the tool auto-generates a name based on the first line of code, prefixed with `[Cell #index]` to help you quickly locate it in your notebook.

## License

MIT
