from datetime import datetime, timedelta, timezone

from conftest import ADMIN, auth


def mk_user(client, h, email, role, name="Persona Prueba"):
    r = client.post("/users", headers=h, json={"email": email, "full_name": name,
                                               "password": "Password123", "role": role})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def setup_world(client):
    admin = auth(client, *ADMIN)
    t1 = mk_user(client, admin, "t1@limd.edu.mx", "docente", "Docente Uno")
    mk_user(client, admin, "t2@limd.edu.mx", "docente", "Docente Dos")
    s1 = mk_user(client, admin, "s1@limd.edu.mx", "estudiante", "Ana Uno")
    s2 = mk_user(client, admin, "s2@limd.edu.mx", "estudiante", "Beto Dos")
    subj = client.post("/subjects", headers=admin, json={"code": "MD", "name": "Matemáticas Discretas"}).json()["id"]
    per = client.post("/periods", headers=admin, json={"name": "SepDic 2026", "year": 2026,
                      "start_date": "2026-09-01", "end_date": "2026-12-18"}).json()["id"]
    g = client.post("/groups", headers=admin, json={"name": "3A", "subject_id": subj, "period_id": per,
                    "cuatrimestre": 3, "teacher_id": t1})
    assert g.status_code == 201, g.text
    gid = g.json()["id"]
    r = client.post(f"/groups/{gid}/students", headers=admin, json={"student_ids": [s1]})
    assert r.status_code == 200
    return admin, gid, s1, s2


def test_login_and_roles(client):
    r = client.post("/auth/login", json={"email": ADMIN[0], "password": "mala"})
    assert r.status_code == 401
    assert client.get("/users").status_code == 401
    admin, gid, s1, _ = setup_world(client)
    stu = auth(client, "s1@limd.edu.mx", "Password123")
    assert client.post("/users", headers=stu, json={"email": "x@limd.edu.mx", "full_name": "X Y",
                       "password": "Password123", "role": "admin"}).status_code == 403
    assert client.get("/users", headers=stu).status_code == 403
    assert client.get("/auth/me", headers=stu).json()["role"] == "estudiante"


def test_soft_delete_blocks_login(client):
    admin, _, s1, _ = setup_world(client)
    assert client.delete(f"/users/{s1}", headers=admin).status_code == 204
    r = client.post("/auth/login", json={"email": "s1@limd.edu.mx", "password": "Password123"})
    assert r.status_code == 401
    assert any(u["id"] == s1 and not u["is_active"] for u in client.get("/users", headers=admin).json())


def test_full_flow_and_metrics(client):
    admin, gid, s1, s2 = setup_world(client)
    t1 = auth(client, "t1@limd.edu.mx", "Password123")
    t2 = auth(client, "t2@limd.edu.mx", "Password123")
    st1 = auth(client, "s1@limd.edu.mx", "Password123")
    st2 = auth(client, "s2@limd.edu.mx", "Password123")

    p = client.post("/practices", headers=t1, json={"title": "Práctica 1", "activities": [
        {"title": "Tabla", "lab_key": "logica"}, {"title": "Conjuntos", "lab_key": "conjuntos"}]})
    assert p.status_code == 201, p.text
    pid, acts = p.json()["id"], p.json()["activities"]
    due = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    # otro docente no puede asignar a un grupo ajeno ni modificar práctica ajena
    assert client.post(f"/practices/{pid}/assignments", headers=t2, json={"group_id": gid}).status_code == 403
    a = client.post(f"/practices/{pid}/assignments", headers=t1,
                    json={"group_id": gid, "due_date": due, "max_attempts": 2})
    assert a.status_code == 201, a.text
    aid = a.json()["id"]
    assert client.post(f"/practices/{pid}/assignments", headers=t1, json={"group_id": gid}).status_code == 409

    # el estudiante ajeno al grupo no ve la práctica ni puede iniciar intento
    assert client.get("/assignments", headers=st2).json() == []
    assert client.post("/attempts/start", headers=st2,
                       json={"assignment_id": aid, "activity_id": acts[0]["id"]}).status_code == 404
    assert [x["id"] for x in client.get("/assignments", headers=st1).json()] == [aid]

    # intento 1: éxito
    r = client.post("/attempts/start", headers=st1, json={"assignment_id": aid, "activity_id": acts[0]["id"]})
    assert r.status_code == 201, r.text
    att1 = r.json()["id"]
    again = client.post("/attempts/start", headers=st1, json={"assignment_id": aid, "activity_id": acts[0]["id"]})
    assert again.status_code == 200 and again.json()["id"] == att1  # reanuda
    ev = client.post("/events/batch", headers=st1, json={"events": [
        {"event_type": "operacion", "lab_key": "logica", "attempt_id": att1, "payload": {"expr": "p AND q"}},
        {"event_type": "ejecucion", "lab_key": "logica", "attempt_id": att1}]})
    assert ev.status_code == 201 and len(ev.json()) == 2
    # no se puede colgar eventos de un intento ajeno
    assert client.post("/events", headers=st2, json={"event_type": "error", "attempt_id": att1}).status_code == 403
    assert client.post(f"/attempts/{att1}/submit", headers=st1, json={"score": 11}).status_code == 422
    s = client.post(f"/attempts/{att1}/submit", headers=st1, json={"score": 8, "errors": 1})
    assert s.status_code == 200 and s.json()["success"] is True and s.json()["status"] == "enviado"
    assert client.post(f"/attempts/{att1}/submit", headers=st1, json={"score": 9}).status_code == 409

    # intento 2: fallo; intento 3: excede max_attempts
    att2 = client.post("/attempts/start", headers=st1,
                       json={"assignment_id": aid, "activity_id": acts[0]["id"]}).json()["id"]
    assert client.post(f"/attempts/{att2}/submit", headers=st1, json={"score": 4, "errors": 3}).status_code == 200
    assert client.post("/attempts/start", headers=st1,
                       json={"assignment_id": aid, "activity_id": acts[0]["id"]}).status_code == 409

    # métricas individuales
    m = client.get(f"/metrics/students/{s1}", headers=t1)
    assert m.status_code == 200, m.text
    m = m.json()
    assert m["stats"]["attempts_total"] == 2 and m["stats"]["submitted"] == 2
    assert m["stats"]["avg_score_pct"] == 60.0 and m["stats"]["success_rate_pct"] == 50.0
    assert m["stats"]["total_errors"] == 4
    assert m["progress_pct"] == 50.0 and m["activities_completed"] == 1 and m["activities_expected"] == 2
    assert m["events_by_type"]["envio"] == 2 and m["events_by_type"]["practica_inicio"] == 2
    assert m["accesos"] >= 1
    assert client.get(f"/metrics/students/{s1}", headers=st1).status_code == 200
    assert client.get(f"/metrics/students/{s1}", headers=st2).status_code == 403
    assert client.get(f"/metrics/students/{s1}", headers=t2).status_code == 403

    # métricas de grupo
    g = client.get(f"/metrics/groups/{gid}", headers=t1)
    assert g.status_code == 200, g.text
    g = g.json()
    assert g["students_count"] == 1 and g["stats"]["submitted"] == 2 and g["progress_pct"] == 50.0
    assert g["by_lab"][0]["lab_key"] == "logica" and g["by_assignment"][0]["completion_pct"] == 50.0
    assert client.get(f"/metrics/groups/{gid}", headers=t2).status_code == 403
    assert client.get(f"/metrics/groups/{gid}", headers=st1).status_code == 403

    # alcance de listados
    assert len(client.get("/attempts", headers=t1).json()) == 2
    assert client.get("/attempts", headers=t2).json() == []
    assert len(client.get("/attempts", headers=st1).json()) == 2
    evs = client.get("/events", headers=t1, params={"student_id": s1, "event_type": "operacion"}).json()
    assert len(evs) == 1 and evs[0]["payload"] == {"expr": "p AND q"}
    assert client.get("/events", headers=t2).json() == []


def test_validation(client):
    admin = auth(client, *ADMIN)
    bad = client.post("/users", headers=admin, json={"email": "no-es-correo", "full_name": "X Y",
                      "password": "Password123", "role": "docente"})
    assert bad.status_code == 422
    short = client.post("/users", headers=admin, json={"email": "a@limd.edu.mx", "full_name": "X Y",
                        "password": "123", "role": "docente"})
    assert short.status_code == 422
    assert client.post("/periods", headers=admin, json={"name": "P", "year": 2026,
                       "start_date": "2026-12-01", "end_date": "2026-01-01"}).status_code == 422
