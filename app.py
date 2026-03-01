import pandas as pd
from flask import Flask, render_template, request, jsonify
from openai import OpenAI
import json
import os
from flask_cors import CORS
app = Flask(__name__)
CORS(app, resources=r'/*')  #
app = Flask(__name__)

# --- 1. 数据加载与预处理 ---
DATA_PATH = "data.xls" 
try:
    df = pd.read_excel(DATA_PATH)
    df = df.fillna("")
    print(f"成功加载数据集，共 {len(df)} 条岗位数据")
except Exception as e:
    print(f"数据加载失败: {e}")
    df = pd.DataFrame()

# --- 2. 硅基流动配置 ---
client = OpenAI(
    api_key="sk-lklzmgchlhrodiaxmvcvzfzfpwksbgpqbxnwthqokrftayub", 
    base_url="https://api.siliconflow.cn/v1"
)
MODEL_NAME = "deepseek-ai/DeepSeek-V3" 

class CareerChatbot:
    def __init__(self, datasource):
        self.df = datasource
        self.full_network = {"nodes": [], "edges": []}
        self.node_ids = set()
        
        # --- 模型 A 的 Prompt：专注于深度职业画像分析 ---
        self.mentor_prompt = """
        你是一个顶级的职业导师和HR专家。请根据用户需求提供极其详尽的岗位画像。
        必须以 JSON 格式返回以下结构：
        {
            "analysis": "对用户现状、潜力及MBTI性格的深度分析...",
            "careers": [
                {
                    "title": "职业名称",
                    "match_reason": "匹配理由",
                    "salary_range": "薪资范围",
                    "description": "职业定义",
                    "requirement_profile": {
                        "professional_skills": ["技能1", "技能2"],
                        "certificates": ["证书A", "证书B"],
                        "soft_skills": [
                            {"name": "创新能力", "level": "高", "desc": "具体表现"},
                            {"name": "学习能力", "level": "极高", "desc": "具体表现"},
                            {"name": "抗压能力", "level": "中", "desc": "具体表现"},
                            {"name": "沟通能力", "level": "高", "desc": "具体表现"}
                        ],
                        "internship_experience": "建议的实习/项目背景",
                        "education_bg": "推荐学历及专业"
                    }
                }
            ],
            "suggestions": ["追问1", "追问2"]
        }
        """
        
        # --- 模型 B 的 Prompt：专注于知识图谱构建 ---
        self.graph_expert_prompt = """
        你是一个知识图谱专家。我会给你一段职业分析。请提取其中的核心逻辑。
        1. 节点：包含用户、职业、技能、证书。
        2. 关系：包含匹配、欠缺、提升途径。
        注意：尽量连接到已有的节点名称。返回增量 JSON：
        {
            "new_nodes": [{"id": "ID", "label": "名称", "group": "user/main/skill_have/skill_need"}],
            "new_edges": [{"from": "ID", "to": "ID", "label": "关系"}]
        }
        """

    def _search_local_jobs(self, user_message, limit=5):
        """修复：补全缺失的本地检索函数"""
        if self.df.empty: return []
        
        # 提取关键词
        search_target = user_message[:4]
        keywords = ["开发", "分析", "经理", "设计", "运营", "教师", "算法"]
        for k in keywords:
            if k in user_message:
                search_target = k
                break

        mask = (
            self.df['岗位名称'].str.contains(search_target, case=False, na=False) |
            self.df['所属行业'].str.contains(search_target, case=False, na=False)
        )
        results = self.df[mask].head(limit)
        
        jobs = []
        for _, row in results.iterrows():
            jobs.append({
                "company": str(row.get('公司名称', '未知')),
                "position": str(row.get('岗位名称', '未知')),
                "salary": str(row.get('薪资范围', '面议')),
                "location": str(row.get('地址', '全国')),
                "link": str(row.get('岗位来源地址', '#'))
            })
        return jobs

    def process_message(self, message):
        # 1. 检索本地岗位
        local_jobs = self._search_local_jobs(message)

        # 2. 模型 A：生成深度分析和画像
        mentor_res = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": self.mentor_prompt},
                {"role": "user", "content": f"用户需求：{message}\n参考本地数据：{local_jobs}"}
            ],
            response_format={"type": "json_object"}
        )
        report_data = json.loads(mentor_res.choices[0].message.content)

        # 3. 模型 B：提取图谱 (双模型协作)
        existing_context = f"已有节点：{[n['label'] for n in self.full_network['nodes']]}"
        graph_res = client.chat.completions.create(
            model=MODEL_NAME, # 此处也可换成 DeepSeek-R1 增强逻辑
            messages=[
                {"role": "system", "content": self.graph_expert_prompt},
                {"role": "user", "content": f"分析文本：{report_data['analysis']}\n{existing_context}"}
            ],
            response_format={"type": "json_object"}
        )
        graph_data = json.loads(graph_res.choices[0].message.content)

        # 4. 增量合并图谱
        if "new_nodes" in graph_data:
            for node in graph_data["new_nodes"]:
                node_id = str(node["id"])
                if node_id not in self.node_ids:
                    self.full_network["nodes"].append(node)
                    self.node_ids.add(node_id)
        
        if "new_edges" in graph_data:
            for edge in graph_data["new_edges"]:
                self.full_network["edges"].append(edge)

        # 5. 组合最终响应
        return {
            "analysis": report_data.get("analysis"),
            "careers": report_data.get("careers"),
            "real_job_matches": local_jobs,
            "network": self.full_network, # 返回积累的大图谱
            "suggestions": report_data.get("suggestions", [])
        }

# --- 初始化与路由 ---
chatbot = CareerChatbot(df)

@app.route('/')
def login():
    return render_template('login.html')

@app.route('/main')
def index():
    return render_template('test.html')

@app.route('/chat', methods=['POST'])
def chat():
    data = request.get_json()
    user_msg = data.get('message', '')
    try:
        res = chatbot.process_message(user_msg)
        return jsonify({'success': True, 'response': res})
    except Exception as e:
        print(f"Error: {e}")
        return jsonify({'success': False, 'error': str(e)})

if __name__ == '__main__':
    app.run(debug=True, port=5000)