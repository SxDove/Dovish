"""
GAT (Graph Attention Network) 模型

输入: 股票节点特征 (情感分, 基本面指标...)
      邻接矩阵 (同题材+供应链关系)
过程: GATConv 信息传播 (注意力机制自动学习"谁对谁影响大")
输出: 传播后的股票嵌入向量 + 传导影响分
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.nn import GATConv


class StockGAT(nn.Module):
    """
    双层的 GAT 模型

    第一层: 新闻情感沿产业链传导
    第二层: 聚合高阶邻居影响

    forward 返回:
        graph_embedding: 图感知的股票嵌入 (用于下游任务)
        propagation_gain: 传导增益（GNN带来的增量）
    """

    def __init__(self, in_dim: int = 3, hidden_dim: int = 32, out_dim: int = 16, heads: int = 4):
        super().__init__()
        self.conv1 = GATConv(in_dim, hidden_dim, heads=heads, concat=True)
        self.conv2 = GATConv(hidden_dim * heads, out_dim, heads=1, concat=False)
        self._init_weights()

    def _init_weights(self):
        for p in self.parameters():
            if p.dim() > 1:
                nn.init.xavier_uniform_(p)

    def forward(self, x, edge_index):
        """
        x: [num_nodes, in_dim]  节点特征
        edge_index: [2, num_edges]  边

        返回:
        embedding: [num_nodes, out_dim]  图嵌入
        gain: [num_nodes]  传导增益
        """
        # 第一层: 消息传播
        h = self.conv1(x, edge_index)
        h = F.elu(h)
        h = F.dropout(h, p=0.2, training=self.training)

        # 第二层: 高阶聚合
        embedding = self.conv2(h, edge_index)

        # 传导增益 = GNN输出在情感维度上的增量
        # 简单版本: 用第一个特征的差值估计
        origin = x[:, 0:1]  # 原始情感分
        enhanced = embedding[:, 0:1]  # GNN增强后的情感
        gain = (enhanced - origin).detach().squeeze()

        return embedding, gain


class PropagationAnalyzer:
    """
    传导分析工具

    给定GNN模型和图, 计算:
    1. 每只股票的传导增益
    2. 谁影响了谁（注意力权重）
    3. 产业链传导路径
    """

    def __init__(self, model: StockGAT, graph: dict):
        self.model = model
        self.graph = graph

    def analyze(self):
        """全量分析"""
        self.model.eval()
        with torch.no_grad():
            x = self.graph["node_feat"]
            edge_index = self.graph["edge_index"]
            embedding, gain = self.model(x, edge_index)
        return {
            "embedding": embedding.numpy(),
            "gain": gain.numpy().tolist(),
            "codes": self.graph["codes"],
            "themes": self.graph["themes"],
        }

    def get_propagation_flow(self, source_code: str):
        """
        模拟从某只股票出发的传导路径

        返回: {被影响股票: 影响强度}
        """
        self.model.eval()
        with torch.no_grad():
            x = self.graph["node_feat"].clone()
            edge_index = self.graph["edge_index"]
            idx = self.graph["codes"].index(source_code)

            # 给源股票一个脉冲
            x[idx, 0] = 1.0

            # 一次前向传播
            _, gain = self.model(x, edge_index)
            gain = gain.numpy()

        # 其他股票获得的传导增益
        flow = {}
        for i, code in enumerate(self.graph["codes"]):
            if code != source_code and gain[i] != 0:
                flow[code] = float(gain[i])
        return dict(sorted(flow.items(), key=lambda kv: -abs(kv[1])))


def init_model(graph: dict) -> StockGAT:
    """初始化GNN模型"""
    in_dim = graph["node_feat"].shape[1]
    model = StockGAT(in_dim=in_dim, hidden_dim=32, out_dim=16)
    return model


def compute_self_supervised_loss(embedding, edge_index):
    """
    自监督损失: 让有边相连的股票embedding更相似
    （不需要标签也能训练）
    """
    src, dst = edge_index
    pos_sim = F.cosine_similarity(embedding[src], embedding[dst])
    # 随机取负样本
    neg_dst = torch.randint(0, embedding.size(0), dst.size())
    neg_sim = F.cosine_similarity(embedding[src], embedding[neg_dst])
    loss = -torch.log(torch.sigmoid(pos_sim - neg_sim) + 1e-8).mean()
    return loss


if __name__ == "__main__":
    from build_graph import build_graph

    # 构建图
    graph = build_graph()

    # 初始化模型
    model = init_model(graph)
    print(f"模型参数: {sum(p.numel() for p in model.parameters())}")

    # 测试前向传播
    with torch.no_grad():
        emb, gain = model(graph["node_feat"], graph["edge_index"])
    print(f"输出嵌入 shape: {emb.shape}")
    print(f"传导增益: {gain.numpy().round(3)}")

    # 测试传导分析
    analyzer = PropagationAnalyzer(model, graph)
    flow = analyzer.get_propagation_flow("688155")  # 新能源汽车龙头
    print(f"\n从 688155 出发的传导:")
    for code, g in flow.items():
        print(f"  → {code} 增益:{g:+.4f}")
