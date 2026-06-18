"""
动态股票关系图

完全依赖 mx-skills 实时数据，无硬编码。
每次构建从东方财富拉取当前热门股票，按题材自动建图。

返回的 node_feat / edge_index 是 Python 原生类型（list / tuple），
需要 torch tensor 的地方自行转换。
"""

from app.services.dynamic_graph import fetch_and_build, build_dynamic_graph, fetch_hot_stocks, _is_theme_tag

async def build_graph_async(max_stocks: int = 20) -> dict:
    """异步构建动态图。"""
    return await fetch_and_build(max_stocks=max_stocks)


def build_graph(max_stocks: int = 20) -> dict:
    """同步构建动态图。"""
    import asyncio
    return asyncio.run(fetch_and_build(max_stocks=max_stocks))


def print_graph_info(graph: dict):
    """打印图信息。"""
    print(f"节点数: {graph['num_nodes']}")
    print(f"边数: {len(graph['edge_index'])}")
    print(f"特征数: {len(graph['node_feat'])}")
    if graph['num_nodes'] == 0:
        print("图为空")
        return
    for i, code in enumerate(graph["codes"]):
        themes = graph["themes"].get(code, [])
        theme_tags = [t for t in themes if _is_theme_tag(t)]
        score = graph["node_feat"][i][0] if graph["node_feat"] else 0
        print(f"{code:>6s} {graph['names'][i]:8s} | 情感:{score:+.2f} | 题材:{','.join(theme_tags[:3])}")


if __name__ == "__main__":
    g = build_graph()
    print_graph_info(g)
    if g['num_nodes'] > 0:
        print(f"\n图构建完成！{g['num_nodes']}节点, {len(g['edge_index'])}边")
