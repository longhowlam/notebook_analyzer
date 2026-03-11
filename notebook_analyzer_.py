import json
import re
import ast
import argparse
import sys
import networkx as nx
from collections import defaultdict
import numpy as np
import os

class NotebookAnalyzer:
    def __init__(self):
        self.common_local = {'i', 'j', 'k', 'x', 'y', 'n', 'e', 'f', 'v', 'idx', 'item', 'row', 'col', 'key', 'val', 'value', '_'}

    def get_cell_name(self, cell, index):
        """Extract meaningful name for a cell."""
        metadata = cell.get('metadata', {})
        
        if metadata.get('title'):
            return metadata['title']
        
        if metadata.get('resultVariableName'):
            name = f"SQL → {metadata['resultVariableName']}"
            return f"[Cell {index}] {name}"
        
        source = ''.join(cell.get('source', []))
        
        if cell.get('cell_type') == 'markdown':
            first_line = source.strip().split('\n')[0]
            name = first_line[:40].replace('#', '').strip() or f"Markdown"
            return f"[Cell {index}] {name}"
        
        first_line = source.strip().split('\n')[0][:50]
        if first_line.startswith('!'):
            parts = first_line[1:].split()
            name = f"Install: {parts[1] if len(parts) > 1 else parts[0][:20]}"
            return f"[Cell {index}] {name}"
        if first_line.startswith('def '):
            func_name = re.search(r'def\s+(\w+)', first_line)
            name = f"Func: {func_name.group(1)}" if func_name else first_line
            return f"[Cell {index}] {name}"
        if first_line.startswith('class '):
            name = first_line[:40]
            return f"[Cell {index}] {name}"
        if first_line.startswith('import ') or first_line.startswith('from '):
            parts = first_line.split()
            im_name = parts[1] if len(parts) > 1 else "..."
            name = f"Imports ({im_name[:20]}...)"
            return f"[Cell {index}] {name}"
        
        name = first_line[:35] + '...' if len(first_line) > 35 else first_line or "Empty"
        return f"[Cell {index}] {name}"

    def extract_variables(self, source):
        """Extract defined and used variables using AST."""
        defined = set()
        used = set()
        
        try:
            # Handle ipython magics by commenting them out for AST parsing
            clean_source = []
            for line in source.split('\n'):
                if line.strip().startswith('%') or line.strip().startswith('!'):
                    clean_source.append('# ' + line)
                else:
                    clean_source.append(line)
            
            tree = ast.parse('\n'.join(clean_source))
            
            for node in ast.walk(tree):
                # Defined variables (assignments)
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    if not node.id.startswith('_') and node.id not in self.common_local:
                        defined.add(node.id)
                elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    if not node.name.startswith('_'):
                        defined.add(node.name)
                        
                # Used variables (loads)
                elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    if node.id not in self.common_local:
                        used.add(node.id)
        except Exception:
            # Fallback to regex if AST fails (e.g. invalid syntax in a cell)
            defined.update(re.findall(r'^(\w+)\s*=(?!=)', source, re.MULTILINE))
            used.update(re.findall(r'\b(\w+)\b', source))
            
        return defined, used

    def analyze(self, notebook_path):
        """Parse notebook and build dependency graph."""
        if not os.path.exists(notebook_path):
            raise FileNotFoundError(f"Notebook not found: {notebook_path}")
            
        with open(notebook_path, 'r', encoding='utf-8') as f:
            nb = json.load(f)
        
        cells = []
        defined_vars_map = {} # variable -> cell_id
        
        # First pass: identify all defined variables
        for i, cell in enumerate(nb.get('cells', [])):
            cell_id = cell.get('id', f'cell_{i}')
            cell_name = self.get_cell_name(cell, i)
            source = ''.join(cell.get('source', []))
            
            # Skip cells without source
            if not source.strip():
                continue
                
            defined, used = self.extract_variables(source)
            
            # Special metadata handling
            result_var = cell.get('metadata', {}).get('resultVariableName')
            if result_var:
                defined.add(result_var)
                
            for var in defined:
                defined_vars_map[var] = cell_id
                
            cells.append({
                'id': cell_id, 
                'name': cell_name, 
                'index': i, 
                'source': source, 
                'defined': defined,
                'used': used
            })
        
        # Second pass: build graph
        G = nx.DiGraph()
        id_to_name = {c['id']: c['name'] for c in cells}
        
        for cell in cells:
            G.add_node(cell['id'], name=cell['name'], index=cell['index'])
            
        for cell in cells:
            for var in cell['used']:
                if var in defined_vars_map and defined_vars_map[var] != cell['id']:
                    G.add_edge(defined_vars_map[var], cell['id'], variable=var)
                    
        return G, cells, id_to_name

    def calculate_metrics(self, G, id_to_name):
        """Calculate network KPIs for the dependency graph."""
        kpis = {
            'nodes': G.number_of_nodes(),
            'edges': G.number_of_edges(),
            'density': nx.density(G),
            'is_dag': nx.is_directed_acyclic_graph(G),
        }
        
        if kpis['nodes'] > 0:
            in_deg = nx.in_degree_centrality(G)
            out_deg = nx.out_degree_centrality(G)
            
            kpis['hub_cells'] = [(id_to_name[k], v) for k, v in sorted(out_deg.items(), key=lambda x: -x[1])[:5] if v > 0]
            kpis['dependent_cells'] = [(id_to_name[k], v) for k, v in sorted(in_deg.items(), key=lambda x: -x[1])[:5] if v > 0]
            
            if kpis['is_dag']:
                kpis['longest_path'] = nx.dag_longest_path_length(G)
                generations = list(nx.topological_generations(G))
                kpis['execution_layers'] = [[id_to_name[c] for c in gen] for gen in generations]
            else:
                kpis['longest_path'] = 0
                kpis['execution_layers'] = []
                
        return kpis

    def get_messiness_report(self, G, kpis, id_to_name):
        """Calculate notebook messiness score (0-100, lower is better)."""
        n_nodes = G.number_of_nodes()
        if n_nodes <= 1:
            return 0, {}, [], []
        
        scores = {}
        issues = []
        
        # 1. Coupling
        density = kpis['density']
        scores['coupling'] = min(100, (density / 0.15) * 100)
        if density > 0.2:
            issues.append(f"⚠️  High coupling (density={density:.2f}): cells are too interdependent")
            
        # 2. Chain Depth
        longest = kpis.get('longest_path', 0)
        scores['chain_depth'] = min(100, (longest / n_nodes) * 150)
        if longest > 5:
            issues.append(f"⚠️  Long dependency chain ({longest} cells): hard to follow logic")
            
        # 3. Bottlenecks (Concentration)
        in_degrees = [d for n, d in G.in_degree()]
        max_in = max(in_degrees) if in_degrees else 0
        scores['bottlenecks'] = min(100, (max_in / n_nodes) * 200)
        if max_in > 4:
            issues.append(f"⚠️  Bottleneck cell with {max_in} dependencies: consider splitting")
            
        # 4. God Cells (Hubs)
        out_degrees = [d for n, d in G.out_degree()]
        max_out = max(out_degrees) if out_degrees else 0
        scores['god_cells'] = min(100, (max_out / n_nodes) * 150)
        if max_out > 5:
            issues.append(f"⚠️  God cell feeds {max_out} others: extract reusable functions")
            
        # 5. Circular Dependencies
        cycles = []
        if not kpis['is_dag']:
            scores['circular_deps'] = 100
            try:
                raw_cycles = list(nx.simple_cycles(G))
                for cycle in raw_cycles:
                    cycle_edges = []
                    for i in range(len(cycle)):
                        u, v = cycle[i], cycle[(i+1)%len(cycle)]
                        var = G.get_edge_data(u, v).get('variable', '?')
                        cycle_edges.append({'from': id_to_name[u], 'to': id_to_name[v], 'variable': var})
                    cycles.append({'cells': [id_to_name[n] for n in cycle], 'edges': cycle_edges, 'length': len(cycle)})
                issues.append(f"🚨 {len(cycles)} circular dependency detected: notebook may fail on fresh run")
            except: pass
        else:
            scores['circular_deps'] = 0
            
        # 6. Isolation
        isolated = sum(1 for n in G.nodes() if G.in_degree(n) == 0 and G.out_degree(n) == 0)
        scores['isolation'] = (isolated / n_nodes) * 100
        if isolated > n_nodes * 0.3:
            issues.append(f"⚠️  {isolated} isolated cells ({isolated/n_nodes*100:.0f}%): consider removing")
            
        weights = {
            'coupling': 0.20,
            'chain_depth': 0.15,
            'bottlenecks': 0.20,
            'god_cells': 0.20,
            'circular_deps': 0.15,
            'isolation': 0.10
        }
        
        total_score = sum(scores[k] * weights[k] for k in weights if k in scores)
        return total_score, scores, issues, cycles

    def plot_graph(self, G, id_to_name, output_path=None):
        """Visualize the dependency graph using matplotlib."""
        import os
        import sys
        
        try:
            import matplotlib
            
            # If we are in a potentially headless environment or displaying is likely to fail
            # we force the Agg backend.
            force_headless = output_path is not None or os.environ.get('DISPLAY') is not None
            
            if force_headless:
                # Setting this before any pyplot import is key
                matplotlib.use('Agg')
                if not output_path:
                    output_path = "notebook_graph.png"
                    print(f"⚠️  Forcing non-interactive mode to avoid Qt/X11 issues. Saving to: {output_path}")

            import matplotlib.pyplot as plt
            plt.figure(figsize=(12, 8))

            # Map IDs to names for labeling
            labels = {n: f"{id_to_name[n][:20]}..." if len(id_to_name[n]) > 20 else id_to_name[n] for n in G.nodes()}
            
            pos = nx.spring_layout(G, k=1.0, seed=42)
            
            # Draw nodes
            nx.draw_networkx_nodes(G, pos, node_size=2000, node_color='skyblue', alpha=0.7)
            
            # Draw edges with labels
            nx.draw_networkx_edges(G, pos, edge_color='gray', arrows=True, arrowsize=20)
            
            edge_labels = {(u, v): d['variable'] for u, v, d in G.edges(data=True)}
            nx.draw_networkx_edge_labels(G, pos, edge_labels=edge_labels, font_size=8)
            
            # Draw labels
            nx.draw_networkx_labels(G, pos, labels, font_size=10, font_family='sans-serif')
            
            plt.title("Notebook Dependency Graph")
            plt.axis('off')
            plt.tight_layout()
            
            if output_path:
                plt.savefig(output_path)
                print(f"📊 Graph saved to: {output_path}")
            else:
                plt.show()
        except Exception as e:
            print(f"❌ Could not generate visualization: {e}")

def print_report(score, sub_scores, issues, cycles, kpis):
    """Print the final report to console."""
    def get_rating(s):
        if s <= 15: return "🟢 EXCELLENT", "Clean, well-structured notebook"
        if s <= 30: return "🟢 GOOD", "Minor improvements possible"
        if s <= 50: return "🟡 FAIR", "Some refactoring recommended"
        if s <= 70: return "🟠 MESSY", "Significant refactoring needed"
        return "🔴 CHAOTIC", "Major restructuring required"

    rating, desc = get_rating(score)
    
    print("\n" + "=" * 60)
    print("📊 NOTEBOOK HEALTH REPORT")
    print("=" * 60)
    print(f"\n{rating}  Score: {score:.1f}/100")
    print(f"{desc}\n")
    
    print("-" * 60)
    print("MESSINESS BREAKDOWN")
    print("-" * 60)
    
    labels = {
        'coupling': 'Coupling (Interdependence)',
        'chain_depth': 'Chain Depth (Flow complexity)',
        'bottlenecks': 'Bottlenecks (High in-degree)',
        'god_cells': 'God Cells (High out-degree)',
        'circular_deps': 'Circular Dependencies',
        'isolation': 'Isolated Cells'
    }
    
    for key, label in labels.items():
        s = sub_scores.get(key, 0)
        bar = '█' * int(s / 10) + '░' * (10 - int(s / 10))
        status = '✓' if s < 30 else '⚠' if s < 60 else '✗'
        print(f"  {status} {label:35} {bar} {s:5.1f}")
        
    if cycles:
        print("\n" + "🚨 CIRCULAR DEPENDENCIES")
        print("-" * 60)
        for i, cycle in enumerate(cycles, 1):
            print(f"  Cycle {i}: {' -> '.join(cycle['cells'])} -> (back to start)")
            
    if issues:
        print("\n" + "💡 RECOMMENDATIONS")
        print("-" * 60)
        for issue in issues:
            print(f"  {issue}")

    print("\n" + "=" * 60)
    print(f"METRICS: Cells: {kpis['nodes']} | Edges: {kpis['edges']} | Density: {kpis['density']:.3f}")
    if kpis.get('hub_cells'):
        print(f"TOP HUB: {kpis['hub_cells'][0][0]}")
    print("=" * 60 + "\n")

def main():
    parser = argparse.ArgumentParser(description="Analyze Jupyter Notebook messiness.")
    parser.add_argument("notebook", help="Path to the .ipynb file")
    parser.add_argument("--plot", action="store_true", help="Plot the dependency graph")
    parser.add_argument("--output", help="Save plot to file instead of showing it")
    args = parser.parse_args()
    
    analyzer = NotebookAnalyzer()
    try:
        G, cells, id_to_name = analyzer.analyze(args.notebook)
        kpis = analyzer.calculate_metrics(G, id_to_name)
        score, sub_scores, issues, cycles = analyzer.get_messiness_report(G, kpis, id_to_name)
        print_report(score, sub_scores, issues, cycles, kpis)
        
        if args.plot or args.output:
            analyzer.plot_graph(G, id_to_name, output_path=args.output)
            
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()