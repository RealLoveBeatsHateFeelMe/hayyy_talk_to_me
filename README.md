
# hayyy MVP 本地运行版

这是一个极简的 hayyy「情绪 → 评分」MVP，支持：

- 在首页输入一段碎碎念（关于 UCI 课程 / 老师 / 宿舍）；
- 调用一个 **简易 heuristic 评分引擎**，自动：
  - 猜测你在说哪个实体；
  - 在对应维度上给出 0~10 的初始分；
- 前端展示评分卡，你可以拖动 slider 修改分数、写备注、选择是否公开；
- 保存后，这条记录会进入数据库；
- 在示例实体页可以看到：
  - 每个维度的平均分；
  - 已公开的匿名备注。

> 目前评分引擎没有连真实 LLM，只是用简单规则模拟，方便你本地跑通整个架构。
> 将来你可以直接在 `scoring_engine.py` 里替换为 OpenAI / DeepSeek 等调用，保持输入输出格式不变。

---

## 如何运行

1. 确保本地安装了 Python 3.10+ 和 pip。

2. 解压本项目：

```bash
unzip hayyy_mvp.zip
cd hayyy_mvp
```

3. 创建虚拟环境（可选但推荐）：

```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
```

4. 安装依赖：

```bash
pip install -r requirements.txt
```

5. 运行 Flask 应用：

```bash
python app.py
```

默认会在 `http://127.0.0.1:5000/` 启动。第一次启动会自动：

- 创建 `hayyy.db`（SQLite）；
- 初始化体验类型：course / professor / dorm；
- 写入几条示例实体：MGMT 30A、ECON 20A、Jingze Zhu、Middle Earth。

---

## 下一步你可以改什么

- 在 `models.py` 里扩展：
  - 新的 `ExperienceType`（比如 `training_gym`）；
  - 新的维度配置（fatigue, enjoyment, social_level...）。
- 在 `scoring_engine.py` 里：
  - 把 `score_text()` 改成真正调用 LLM 的版本；
  - 输入保持为 `engine_input`，输出保持和现在一样的结构即可。
- 在 `templates/index.html` 里：
  - 美化 UI、加多语言文案、做成分页面板；
- 在业务层：
  - 增加用户系统（现在所有记录都写死为 `"anonymous"`）；
  - 限制同一用户对同一实体的计数方式等等。

这个 zip 的目的，是帮你把「前端输入 → 后端 API → 评分引擎 → DB 存储 → 汇总展示」这个闭环先跑通。
之后你可以把它当成“可运行的架构草图”，慢慢往「全体系评价模型 / 协议」进化。
