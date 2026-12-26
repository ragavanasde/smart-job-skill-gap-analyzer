from sqlalchemy.orm import Session

from app.models.resume_history import ResumeHistory


class ResumeHistoryRepository:

    def __init__(self, db: Session):
        self.db = db

    def create(self, history: ResumeHistory):
        self.db.add(history)
        self.db.commit()
        self.db.refresh(history)
        return history

    def get_all_for_user(self, user_id: int):
        return self.db.query(ResumeHistory).filter(ResumeHistory.user_id == user_id, ResumeHistory.available()).order_by(ResumeHistory.uploaded_at.desc()).all()

    def get_latest_for_user(self, user_id: int):
        return self.db.query(ResumeHistory).filter(ResumeHistory.user_id == user_id, ResumeHistory.available()).order_by(ResumeHistory.uploaded_at.desc()).first()

    def get_by_id_for_user(self, id: int, user_id: int):
        return self.db.query(ResumeHistory).filter(ResumeHistory.id == id, ResumeHistory.user_id == user_id, ResumeHistory.available()).first()

    def get_by_id_for_user_for_deletion(self, id: int, user_id: int):
        return self.db.query(ResumeHistory).filter(ResumeHistory.id == id, ResumeHistory.user_id == user_id).with_for_update().first()
