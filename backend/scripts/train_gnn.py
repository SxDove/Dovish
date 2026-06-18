"""
训练 GNN 模型（动态图版）

从东方财富实时热点构建动态图，训练 GNN 做传导分析。
图结构每天/每次运行都不一样，模型参数在节点间共享（GATConv 天然支持动态图）。
"""

import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import torch
from torch.optim import Adam

from app.models.build_graph import build_graph
from app.models.gnn import StockGAT, compute_self_supervised_loss

EPOCHS = 500
LR = 0.01
WEIGHT_DECAY = 5e-4
SAVE_DIR = Path(__file__).resolve().parent.parent / "data"
SAVE_DIR.mkdir(exist_ok=True)


def train():
    print("=" * 50)
    print("GNN 训练 - 动态图自监督学习")
    print("=" * 50)

    print("\n正在拉取实时热点数据构建图...")
    graph = build_graph(max_stocks=20)
    n = graph["num_nodes"]
    print(f"图: {n}节点, {len(graph['edge_index'])}边")

    if n == 0:
        print("错误: 图为空，无法训练")
        return

    x = torch.tensor(graph["node_feat"], dtype=torch.float)
    edges = graph["edge_index"]
    edge_index = torch.tensor(edges, dtype=torch.long).t() if edges else torch.zeros((2, 0), dtype=torch.long)
    print(f"特征: {x.shape}")

    model = StockGAT(in_dim=x.shape[1], hidden_dim=32, out_dim=16)
    optimizer = Adam(model.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)

    print(f"\n开始训练 {EPOCHS} 轮...")
    best_loss = float("inf")
    start = time.time()

    for epoch in range(EPOCHS):
        model.train()
        optimizer.zero_grad()
        embedding, gain = model(x, edge_index)
        loss_graph = compute_self_supervised_loss(embedding, edge_index)
        loss_reg = gain.pow(2).mean() * 0.1
        loss = loss_graph + loss_reg
        loss.backward()
        optimizer.step()
        if (epoch + 1) % 50 == 0:
            elapsed = time.time() - start
            print(f"  Epoch {epoch+1:4d}/{EPOCHS} | loss: {loss.item():.4f} | graph: {loss_graph.item():.4f} | time: {elapsed:.0f}s")
        if loss.item() < best_loss:
            best_loss = loss.item()

    model_path = SAVE_DIR / "gnn_model.pt"
    torch.save(model.state_dict(), model_path)
    print(f"\n✅ 训练完成! 最优 loss: {best_loss:.4f}")
    print(f"   模型已保存: {model_path}")

    print("\n" + "=" * 50)
    print("传导分析")
    print("=" * 50)
    model.eval()
    with torch.no_grad():
        embedding, gain = model(x, edge_index)
    gain = gain.numpy()

    print(f"\n{'代码':>6s} {'名称':8s} | {'涨跌幅':>6s} | {'传导增益':>8s}")
    print("-" * 45)
    for i, code in enumerate(graph["codes"]):
        orig = x[i, 0].item()
        change = graph["stocks"][i]["change_pct"] if "stocks" in graph else orig * 10
        name = graph.get("names", [""] * n)[i]
        print(f"{code:>6s} {name:8s} | {change:+.1f}%  | {gain[i]:+.4f}")

    print("\n传导影响力 Top5:")
    sorted_idx = sorted(range(n), key=lambda i: -abs(gain[i]))
    for i in sorted_idx[:5]:
        name = graph.get("names", [""] * n)[i]
        print(f"  {graph['codes'][i]:>6s} {name:8s} 增益:{gain[i]:+.4f}")

    print(f"\n数据来源: 东方财富妙想 API (实时)")
    print("=" * 50)


if __name__ == "__main__":
    train()
