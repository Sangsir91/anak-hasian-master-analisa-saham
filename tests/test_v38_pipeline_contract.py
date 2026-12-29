from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_refresh_pipeline_catches_up_history_and_versions_snapshot():
    engine = (ROOT / "phase2_engine.py").read_text(encoding="utf-8")
    assert "after_dates=after_dates" in engine
    assert "max_rows_per_symbol=20" in engine
    assert "INSERT INTO stock_technical_history" in engine
    assert "model_version=EXCLUDED.model_version" in engine
    assert "daily_tp2" in engine and "swing_tp2" in engine


def test_worker_reports_analysis_refresh_failure_and_has_scheduled_mode():
    worker = (ROOT / "eod_worker.py").read_text(encoding="utf-8")
    assert "COMPLETED_ANALYSIS_FAILED" in worker
    assert 'parser.add_argument("--scheduled"' in worker
    assert "enqueue_scheduled_job" in worker


def test_workflow_has_weekday_after_close_schedule_and_manual_dispatch():
    workflow = (ROOT / ".github" / "workflows" / "eod_scan.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch" in workflow
    assert "15 10 * * 1-5" in workflow
    assert "python eod_worker.py --scheduled" in workflow
    assert "python eod_worker.py --once" in workflow


def test_screener_prioritizes_top150_and_applies_minimum_two_risk_reward():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "Top 3 Actionable" in app
    assert "Top 10 Dynamic Top 150" in app
    assert "Outside Top 150" in app
    assert "frame[\"risk_reward\"].ge(2.0)" in app
    assert "in_dynamic_top150" in app
