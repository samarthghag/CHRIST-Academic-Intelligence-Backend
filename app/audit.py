from sqlalchemy import text


def record(connection, actor, action, entity_type, entity_id, department_id=None):
    connection.execute(text("""INSERT INTO audit_logs
        (actor_id, action, entity_type, entity_id, department_id)
        VALUES (:actor, :action, :entity_type, :entity_id, :department)"""),
        dict(actor=actor, action=action, entity_type=entity_type,
             entity_id=entity_id, department=department_id))
