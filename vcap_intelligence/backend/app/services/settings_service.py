from sqlalchemy.orm import Session
from ..models import AppSetting

def set_setting(db: Session, key: str, value: str):
    row = db.query(AppSetting).filter_by(key=key).first()
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=key, value=value))
    db.commit()

def get_settings(db: Session):
    return {x.key: x.value for x in db.query(AppSetting).all()}
