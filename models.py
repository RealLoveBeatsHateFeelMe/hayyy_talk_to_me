from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()


class ExperienceEntity(db.Model):
    """
    任何可以被评价的“东西”：课程 / 宿舍 / 餐馆 / 人 / 训练馆 / 其他。
    """
    __tablename__ = "experience_entities"

    id = db.Column(db.Integer, primary_key=True)
    display_name = db.Column(db.String(200), nullable=False)

    # 粗略类型：course / professor / dorm / person / place / other ...
    type_key = db.Column(db.String(50), nullable=True)

    # JSON: ["MGMT 30A", "30A", "mgmt30a"]
    aliases = db.Column(db.JSON)

    # 任意额外信息
    extra_data = db.Column(db.JSON)

    is_active = db.Column(db.Boolean, default=True)

    ratings = db.relationship("Rating", back_populates="entity")

    def __repr__(self):
        return f"<ExperienceEntity id={self.id} name={self.display_name!r}>"


class Rating(db.Model):
    """
    所有评分都落在两根轴上：
    - recommend_score: 推荐程度（0-10，高=更想安利）
    - not_recommend_score: 不推荐程度（0-10，高=更想劝退）
    """
    __tablename__ = "ratings"

    id = db.Column(db.Integer, primary_key=True)

    entity_id = db.Column(
        db.Integer,
        db.ForeignKey("experience_entities.id"),
        nullable=False,
    )

    raw_text = db.Column(db.Text, nullable=False)

    # AI 初始分
    ai_recommend_score = db.Column(db.Float)
    ai_not_recommend_score = db.Column(db.Float)

    # 用户最终确认分（如果为空则用 AI 分聚合）
    final_recommend_score = db.Column(db.Float)
    final_not_recommend_score = db.Column(db.Float)

    # overall 印象：positive / negative / mixed / neutral
    attitude = db.Column(db.String(20))

    public_comment = db.Column(db.Text)  # 给别人看的那句话
    visibility = db.Column(db.String(20), default="private")  # private/public
    status = db.Column(db.String(20), default="draft")        # draft/confirmed

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    entity = db.relationship("ExperienceEntity", back_populates="ratings")

    def __repr__(self):
        return f"<Rating id={self.id} entity_id={self.entity_id}>"


def init_db_with_seed():
    """
    初始化一些示例实体，方便你一开始在广场看到几个对象。
    """
    if ExperienceEntity.query.first():
        return  # 已经有东西了就不再seed

    seed_entities = [
        ExperienceEntity(
            display_name="MGMT 30A - Introduction to Financial Accounting",
            type_key="course",
            aliases=["MGMT 30A", "MGMT30A", "30A"],
            extra_data={"department": "MGMT", "code": "30A"},
        ),
        ExperienceEntity(
            display_name="ECON 20A - Basic Economics I",
            type_key="course",
            aliases=["ECON 20A", "ECON20A", "20A"],
            extra_data={"department": "ECON", "code": "20A"},
        ),
        ExperienceEntity(
            display_name="ICS 31 - Introduction to Programming",
            type_key="course",
            aliases=["ICS 31", "ICS31"],
            extra_data={"department": "ICS", "code": "31"},
        ),
        ExperienceEntity(
            display_name="Middle Earth",
            type_key="dorm",
            aliases=["Middle Earth", "ME dorm"],
            extra_data={"campus": "UCI"},
        ),
        ExperienceEntity(
            display_name="Fast Hot Pot",
            type_key="restaurant",
            aliases=["Fast Hot Pot", "fast hotpot", "fast hot pot"],
            extra_data={"category": "restaurant"},
        ),
    ]

    for e in seed_entities:
        db.session.add(e)

    db.session.commit()
