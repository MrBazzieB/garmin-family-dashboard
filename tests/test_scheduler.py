from garmin_dashboard import scheduler


def test_scheduler_has_one_daily_job_at_the_configured_hour(conn, settings):
    settings.sync_hour = 5
    sched = scheduler.build_scheduler(conn, settings)
    jobs = sched.get_jobs()
    assert len(jobs) == 1
    assert str(jobs[0].trigger.fields[jobs[0].trigger.FIELD_NAMES.index("hour")]) == "5"


def test_scheduled_job_calls_sync_all(conn, settings, monkeypatch):
    called = []
    monkeypatch.setattr(scheduler, "sync_all", lambda c, s: called.append(True) or [])
    sched = scheduler.build_scheduler(conn, settings)
    sched.get_jobs()[0].func()
    assert called == [True]
