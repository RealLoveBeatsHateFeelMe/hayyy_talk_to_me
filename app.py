from flask import Flask, request, jsonify, render_template
from datetime import datetime
import os

from models import db, ExperienceEntity, Rating, init_db_with_seed
from scoring_engine import score_text


def create_app():
    app = Flask(__name__)

    db_path = os.path.join(os.path.dirname(__file__), "hayyy.db")
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + db_path
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)

    with app.app_context():
        db.create_all()
        init_db_with_seed()

    # 首页：说点什么 + 广场入口
    @app.route("/")
    def index():
        # 只展示“至少有一条 confirmed 评分”的 entity
        sample_entities = (
            ExperienceEntity.query.join(Rating, Rating.entity_id == ExperienceEntity.id)
            .filter(
                ExperienceEntity.is_active.is_(True),
                Rating.status == "confirmed",
            )
            .group_by(ExperienceEntity.id)
            .order_by(ExperienceEntity.id.desc())
            .limit(100)
            .all()
        )
        return render_template("index.html", sample_entities=sample_entities)

    # --------- API: 创建 AI 草稿评分 ---------
    @app.route("/api/ratings/draft", methods=["POST"])
    def api_create_draft_rating():
        data = request.get_json() or {}
        raw_text = (data.get("raw_text") or "").strip()

        if not raw_text:
            return jsonify({"error": "raw_text is required"}), 400

        # known entities: 给 LLM 做 matching 参考
        known_entities = []
        entities = ExperienceEntity.query.filter_by(is_active=True).all()
        for e in entities:
            known_entities.append(
                {
                    "entity_id": e.id,
                    "display_name": e.display_name,
                    "type_key": e.type_key or "other",
                    "aliases": e.aliases or [],
                }
            )

        engine_input = {
            "raw_text": raw_text,
            "known_entities": known_entities,
        }

        engine_output = score_text(engine_input)

        subject = engine_output.get("subject") or {}
        scores = engine_output.get("scores") or {}
        attitude = engine_output.get("attitude", "neutral")

        rec = float(scores.get("recommend", 5.0))
        not_rec = float(scores.get("not_recommend", 5.0))

        # ---- 确定 / 创建 entity ----
        matched_id = subject.get("matched_entity_id")
        entity = None
        if matched_id:
            entity = ExperienceEntity.query.get(matched_id)

        if entity is None:
            canonical_name = subject.get("canonical_name") or subject.get("surface_form") or raw_text[:20]
            surface_form = subject.get("surface_form") or canonical_name
            suggested_type = subject.get("suggested_type") or "other"

            if surface_form and surface_form != canonical_name:
                aliases = [surface_form, canonical_name]
            else:
                aliases = [canonical_name]

            entity = ExperienceEntity(
                display_name=canonical_name,
                type_key=suggested_type,
                aliases=aliases,
                extra_data={"source": "auto_from_rating"},
            )
            db.session.add(entity)
            db.session.flush()  # 拿到 entity.id

        # ---- 写入 draft rating ----
        rating = Rating(
            entity_id=entity.id,
            raw_text=raw_text,
            ai_recommend_score=rec,
            ai_not_recommend_score=not_rec,
            attitude=attitude,
            visibility="private",
            status="draft",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.session.add(rating)
        db.session.commit()

        sliders = [
            {
                "key": "recommend",
                "label": "推荐程度",
                "min": 0,
                "max": 10,
                "value": rec,
            },
            {
                "key": "not_recommend",
                "label": "不推荐程度",
                "min": 0,
                "max": 10,
                "value": not_rec,
            },
        ]

        return jsonify(
            {
                "rating_id": rating.id,
                "entity": {
                    "entity_id": entity.id,
                    "display_name": entity.display_name,
                    "type_key": entity.type_key,
                },
                "attitude": attitude,
                "sliders": sliders,
                "raw_text": raw_text,
            }
        )

    # --------- API: 确认评分 ---------
    @app.route("/api/ratings/<int:rating_id>/confirm", methods=["POST"])
    def api_confirm_rating(rating_id):
        rating = Rating.query.get_or_404(rating_id)
        data = request.get_json() or {}

        final_scores = data.get("final_scores")
        if not isinstance(final_scores, dict):
            return jsonify({"error": "final_scores must be a dict"}), 400

        visibility = data.get("visibility", "private")
        if visibility not in ("private", "public"):
            visibility = "private"

        def _clamp(v, default=5.0):
            try:
                v = float(v)
            except (TypeError, ValueError):
                v = default
            return max(0.0, min(10.0, v))

        rec = None
        not_rec = None

        # 规则：
        # - 如果有推荐 slider：用推荐，存 not_recommend = 10 - 推荐
        # - 否则如果只有不推荐 slider：用不推荐，存 recommend = 10 - 不推荐
        # - 否则 fallback: 用 AI 推荐，not = 10 - 推荐
        if "recommend" in final_scores:
            rec = _clamp(final_scores.get("recommend"))
            not_rec = 10.0 - rec
        elif "not_recommend" in final_scores:
            not_rec = _clamp(final_scores.get("not_recommend"))
            rec = 10.0 - not_rec
        else:
            base_rec = rating.ai_recommend_score if rating.ai_recommend_score is not None else 5.0
            rec = _clamp(base_rec)
            not_rec = 10.0 - rec

        rating.final_recommend_score = rec
        rating.final_not_recommend_score = not_rec
        rating.visibility = visibility
        rating.public_comment = rating.raw_text if visibility == "public" else None
        rating.status = "confirmed"
        rating.updated_at = datetime.utcnow()

        db.session.commit()

        return jsonify({"ok": True})

    # --------- 小工具：统一用“推荐”推导“不推荐” ---------
    def _value_or_ai(r: Rating):
        rec_val = r.final_recommend_score if r.final_recommend_score is not None else r.ai_recommend_score
        if rec_val is None:
            return None, None
        try:
            rec_val = float(rec_val)
        except (TypeError, ValueError):
            return None, None
        rec_val = max(0.0, min(10.0, rec_val))
        not_val = 10.0 - rec_val
        return rec_val, not_val

    # --------- API: 聚合摘要（广场 & 查看页用） ---------
    @app.route("/api/entities/<int:entity_id>/summary", methods=["GET"])
    def api_entity_summary(entity_id):
        entity = ExperienceEntity.query.get_or_404(entity_id)

        ratings = Rating.query.filter_by(entity_id=entity.id, status="confirmed").all()

        rec_sum = 0.0
        rec_count = 0
        not_sum = 0.0
        not_count = 0

        for r in ratings:
            rec_val, not_val = _value_or_ai(r)
            if rec_val is not None:
                rec_sum += rec_val
                rec_count += 1
            if not_val is not None:
                not_sum += not_val
                not_count += 1

        rec_avg = rec_sum / rec_count if rec_count else None
        not_avg = not_sum / not_count if not_count else None
        sample_count = rec_count

        comments = []
        for r in ratings:
            if r.visibility == "public" and r.public_comment:
                rec_val, not_val = _value_or_ai(r)
                comments.append(
                    {
                        "id": r.id,
                        "comment": r.public_comment,
                        "recommend": rec_val,
                        "not_recommend": not_val,
                        "attitude": r.attitude or "neutral",
                        "created_at": r.created_at.isoformat() + "Z",
                    }
                )

        return jsonify(
            {
                "entity": {
                    "entity_id": entity.id,
                    "display_name": entity.display_name,
                    "type_key": entity.type_key,
                },
                "recommend": {
                    "avg": round(rec_avg, 2) if rec_avg is not None else None,
                    "count": rec_count,
                },
                "not_recommend": {
                    "avg": round(not_avg, 2) if not_avg is not None else None,
                    "count": not_count,
                },
                "sample_count": sample_count,
                "public_comments": comments,
            }
        )

    # --------- 查看页（HTML） ---------
    @app.route("/entity/<int:entity_id>")
    def entity_summary_page(entity_id):
        entity = ExperienceEntity.query.get_or_404(entity_id)
        ratings = Rating.query.filter_by(entity_id=entity.id, status="confirmed").all()

        rec_sum = 0.0
        rec_count = 0
        not_sum = 0.0
        not_count = 0

        for r in ratings:
            rec_val, not_val = _value_or_ai(r)
            if rec_val is not None:
                rec_sum += rec_val
                rec_count += 1
            if not_val is not None:
                not_sum += not_val
                not_count += 1

        rec_avg = rec_sum / rec_count if rec_count else None
        not_avg = not_sum / not_count if not_count else None
        sample_count = rec_count

        public_ratings = []
        for r in ratings:
            if r.visibility == "public" and r.public_comment:
                rec_val, not_val = _value_or_ai(r)
                public_ratings.append(
                    {
                        "comment": r.public_comment,
                        "recommend": rec_val,
                        "not_recommend": not_val,
                        "attitude": r.attitude or "neutral",
                        "created_at": r.created_at,
                    }
                )

        return render_template(
            "entity_summary.html",
            entity=entity,
            rec_avg=rec_avg,
            rec_count=rec_count,
            not_avg=not_avg,
            not_count=not_count,
            sample_count=sample_count,
            ratings=public_ratings,
        )

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(debug=True)
