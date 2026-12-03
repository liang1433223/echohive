from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.orchestrator import OrchestratorAgent
from app.agents.worker_manager import WorkerManager
from app.config import ConfigManager
from app.memory.store import MemoryStore
from app.models import WakeWordEntry, WorkerStatus
from app.voice.wakeword import build_keywords_file_content, phrase_to_sherpa_zh_tokens


def test_chinese_custom_wakeword_tokenization():
    tokens = phrase_to_sherpa_zh_tokens("小灵小灵")
    assert "x" in tokens
    assert "l" in tokens
    kw_file = build_keywords_file_content(
        [
            WakeWordEntry(id="1", phrase="小灵小灵", boosting_score=1.8, trigger_threshold=0.25, enabled=True),
            WakeWordEntry(id="2", phrase="禁用词", enabled=False),
        ]
    )
    assert "@小灵小灵" in kw_file
    assert "@禁用词" not in kw_file
    assert ":1.80 #0.25" in kw_file


def test_memory_store_persistence_and_recall(tmp_path: Path):
    store = MemoryStore(db_path=tmp_path / "test_mem.db")
    store.add_memory("用户主要使用 Python 3.12 和 Electron 开发桌面应用", category="preference", importance=5)
    store.add_memory("明天下午三点开项目评审会", category="note", importance=3)

    recalled = store.recall("Electron 桌面应用开发", limit=2)
    assert len(recalled) >= 1
    assert "Electron" in recalled[0].content

    msg = store.add_message("user", "你好灵犀", source="voice")
    hist = store.list_messages(limit=10)
    assert any(m.id == msg.id for m in hist)


@pytest.mark.asyncio
async def test_hierarchical_non_blocking_worker_and_orchestrator(tmp_path: Path):
    cfg_mgr = ConfigManager(path=tmp_path / "config.json")
    mem_store = MemoryStore(db_path=tmp_path / "mem.db")
    events = []

    async def on_event(etype, payload):
        events.append((etype, payload))

    wm = WorkerManager(config_manager=cfg_mgr, on_event=on_event)
    orch = OrchestratorAgent(config_manager=cfg_mgr, memory_store=mem_store, worker_manager=wm)

    # Dispatch a real background PowerShell command via custom_cli
    task = await wm.dispatch_task(
        title="后台测试任务",
        instruction="Start-Sleep -Milliseconds 300; Write-Output 'WORKER_DONE_OK'",
        adapter="custom_cli",
        workspace=str(tmp_path),
    )

    # Immediately talk to top-level orchestrator while worker is still running -> must NOT block or interrupt worker
    _, reply = await orch.handle_user_message("查看当前任务进度", source="text")
    assert task.id in reply.content

    # Wait for background worker to finish
    for _ in range(30):
        t = wm.get_task(task.id)
        if t and t.status in (WorkerStatus.COMPLETED, WorkerStatus.FAILED):
            break
        await asyncio.sleep(0.15)

    done_task = wm.get_task(task.id)
    assert done_task is not None
    assert done_task.status == WorkerStatus.COMPLETED
    assert "WORKER_DONE_OK" in done_task.result


def test_fastapi_endpoints():
    from app.main import app

    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True

    voices = client.get("/api/voice/voices")
    assert voices.status_code == 200
    assert len(voices.json()) >= 1

    models = client.get("/api/models")
    assert models.status_code == 200
    assert len(models.json()) == 3


def test_offline_model_import_from_folder_and_zip(tmp_path: Path):
    import zipfile
    from app.models_manager import ModelManager

    mgr = ModelManager(models_dir=tmp_path / "models")
    # Prepare fake tts-aishell3 folder
    src_dir = tmp_path / "incoming" / "vits-icefall-zh-aishell3"
    src_dir.mkdir(parents=True)
    for fname in ("model.onnx", "tokens.txt", "lexicon.txt"):
        (src_dir / fname).write_text("dummy", encoding="utf-8")

    st = mgr.import_from_path("tts-aishell3", src_dir)
    assert st.installed is True
    assert mgr.get_model_dir("tts-aishell3") is not None

    # Test importing from zip archive
    zip_path = tmp_path / "asr.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("nested/model.int8.onnx", "dummy")
        zf.writestr("nested/tokens.txt", "dummy")

    st2 = mgr.import_from_path("asr-sensevoice", zip_path)
    assert st2.installed is True


def test_connectivity_endpoints():
    from app.main import app

    client = TestClient(app)
    # Missing API key should return ok=False with helpful message (not 500)
    r1 = client.post(
        "/api/orchestrator/test",
        json={
            "provider": "openai_compatible",
            "api_base": "https://api.deepseek.com/v1",
            "api_key": "",
            "model": "deepseek-chat",
        },
    )
    assert r1.status_code == 200
    assert r1.json()["ok"] is False

    # Worker test with non-existent command should return ok=False cleanly
    r2 = client.post(
        "/api/workers/test",
        json={"adapter": "claude_code", "command": "nonexistent_cli_xyz_12345"},
    )
    assert r2.status_code == 200
    assert r2.json()["ok"] is False


def test_token_usage_tracking(tmp_path: Path):
    store = MemoryStore(db_path=tmp_path / "usage.db")
    store.record_usage("orchestrator", "deepseek-chat", input_tokens=120, output_tokens=80)
    store.record_usage("worker", "claude_code", input_tokens=1500, output_tokens=600, cost_usd=0.012, task_id="task-1")
    summary = store.get_usage_summary()
    assert summary["orchestrator"]["total_tokens"] == 200
    assert summary["worker"]["total_tokens"] == 2100
    assert summary["grand_total_tokens"] == 2300
    store.clear_usage()
    assert store.get_usage_summary()["grand_total_tokens"] == 0


@pytest.mark.asyncio
async def test_worker_artifact_detection_and_persistence(tmp_path: Path):
    cfg_mgr = ConfigManager(path=tmp_path / "config.json")
    mem_store = MemoryStore(db_path=tmp_path / "art.db")

    async def on_event(etype, payload):
        pass

    async def on_finished(task):
        mem_store.add_artifacts(task.artifacts)

    wm = WorkerManager(config_manager=cfg_mgr, on_event=on_event, on_task_finished=on_finished)
    task = await wm.dispatch_task(
        title="生成鹈鹕骑单车网页",
        instruction="Set-Content -Path 'pelican_bike.html' -Value '<html><body>Pelican Bike</body></html>'",
        adapter="custom_cli",
        workspace=str(tmp_path),
    )

    for _ in range(30):
        t = wm.get_task(task.id)
        if t and t.status in (WorkerStatus.COMPLETED, WorkerStatus.FAILED):
            break
        await asyncio.sleep(0.15)

    done = wm.get_task(task.id)
    assert done is not None
    assert done.status == WorkerStatus.COMPLETED
    assert any(a.name == "pelican_bike.html" and a.kind == "html" and a.action == "created" for a in done.artifacts)

    saved = mem_store.list_artifacts(task_id=task.id)
    assert len(saved) >= 1
    assert saved[0].name == "pelican_bike.html"


@pytest.mark.asyncio
async def test_worker_task_persists_across_restart_and_memory_update(tmp_path: Path):
    cfg_mgr = ConfigManager(path=tmp_path / "config.json")
    mem_store = MemoryStore(db_path=tmp_path / "persist.db")

    async def on_event(etype, payload):
        pass

    wm1 = WorkerManager(config_manager=cfg_mgr, on_event=on_event, memory_store=mem_store)
    task = await wm1.dispatch_task(
        title="持久化测试任务",
        instruction="Write-Output 'PERSIST_OK'",
        adapter="custom_cli",
        workspace=str(tmp_path),
    )
    for _ in range(30):
        t = wm1.get_task(task.id)
        if t and t.status in (WorkerStatus.COMPLETED, WorkerStatus.FAILED):
            break
        await asyncio.sleep(0.15)

    # Simulate app restart with a fresh WorkerManager reading the same SQLite store
    wm2 = WorkerManager(config_manager=cfg_mgr, on_event=on_event, memory_store=mem_store)
    restored = wm2.get_task(task.id)
    assert restored is not None
    assert restored.status == WorkerStatus.COMPLETED
    assert "PERSIST_OK" in restored.result

    # Verify memory update API
    m = mem_store.add_memory("旧内容", category="note", tags=["a"], importance=2)
    updated = mem_store.update_memory(m.id, "新详细内容", category="preference", tags=["b", "c"], importance=5)
    assert updated is not None
    assert updated.content == "新详细内容"
    assert updated.category == "preference"
    assert updated.tags == ["b", "c"]
    assert updated.importance == 5


def test_multi_conversation_sessions(tmp_path: Path):
    store = MemoryStore(db_path=tmp_path / "convs.db")
    c1 = store.create_conversation("新对话")
    c2 = store.create_conversation("项目规划")

    store.add_message("user", "帮我画一个鹈鹕骑单车", conversation_id=c1.id)
    store.add_message("user", "讨论一下架构设计", conversation_id=c2.id)

    convs = {c.id: c for c in store.list_conversations()}
    assert convs[c1.id].title == "帮我画一个鹈鹕骑单车"
    assert convs[c1.id].message_count == 1
    assert len(store.list_messages(conversation_id=c1.id)) == 1
    assert len(store.list_messages(conversation_id=c2.id)) == 1

    assert store.delete_conversation(c1.id) is True
    assert c1.id not in {c.id for c in store.list_conversations()}


@pytest.mark.asyncio
async def test_orchestrator_does_not_auto_dispatch_without_confirmation(tmp_path: Path):
    cfg_mgr = ConfigManager(path=tmp_path / "config.json")
    mem_store = MemoryStore(db_path=tmp_path / "confirm.db")

    async def on_event(etype, payload):
        pass

    wm = WorkerManager(config_manager=cfg_mgr, on_event=on_event)
    orch = OrchestratorAgent(config_manager=cfg_mgr, memory_store=mem_store, worker_manager=wm)

    # First mention of a task should ask for confirmation, NOT dispatch immediately
    _, reply = await orch.handle_user_message("帮我写一个鹈鹕骑单车网页", source="text")
    assert len(wm.list_tasks()) == 0
    assert "确认" in reply.content


@pytest.mark.asyncio
async def test_pipeline_hitl_approval_scheduler_and_streaming_tts(tmp_path: Path):
    from app.models import CreateScheduleRequest, PipelineStepSpec
    from app.scheduler import AutomationScheduler
    from app.voice.tts import split_sentences_for_streaming

    # 1. Streaming TTS sentence splitting
    sents = split_sentences_for_streaming("你好，我是灵犀！后台任务已经完成了。你可以去工作产物页面查看详情。")
    assert len(sents) >= 2

    # 2. High-risk HITL approval gate
    cfg_mgr = ConfigManager(path=tmp_path / "config.json")
    mem_store = MemoryStore(db_path=tmp_path / "adv.db")

    async def on_event(etype, payload):
        pass

    wm = WorkerManager(config_manager=cfg_mgr, on_event=on_event, memory_store=mem_store)
    risky = await wm.dispatch_task(
        title="高危测试",
        instruction="Remove-Item -Path 'dummy.txt' -ErrorAction SilentlyContinue",
        adapter="custom_cli",
        workspace=str(tmp_path),
    )
    assert risky.status == WorkerStatus.WAITING_APPROVAL
    rejected = await wm.reject_task(risky.id)
    assert rejected is not None and rejected.status == WorkerStatus.CANCELLED

    # 3. Multi-step pipeline handoff
    pipe = await wm.dispatch_pipeline(
        name="双步接力测试",
        steps=[
            PipelineStepSpec(title="步骤1", instruction="Write-Output 'STEP1_OK'", adapter="custom_cli"),
            PipelineStepSpec(title="步骤2", instruction="Write-Output 'STEP2_OK'", adapter="custom_cli"),
        ],
        workspace=str(tmp_path),
    )
    for _ in range(40):
        if pipe.status in ("completed", "failed", "cancelled"):
            break
        await asyncio.sleep(0.15)
    assert pipe.status == "completed"
    assert len(pipe.task_ids) == 2

    # 4. Persistent schedule creation & toggle
    async def on_trigger(item):
        pass

    sched = AutomationScheduler(memory_store=mem_store, on_trigger=on_trigger)
    item = sched.create(
        CreateScheduleRequest(name="晨间巡检", schedule_type="daily", daily_time="09:00", prompt="检查状态")
    )
    assert len(mem_store.list_schedules()) == 1
    toggled = sched.toggle(item.id)
    assert toggled is not None and toggled.enabled is False

    # 5. Auto memory extraction
    orch = OrchestratorAgent(config_manager=cfg_mgr, memory_store=mem_store, worker_manager=wm)
    await orch.handle_user_message("我平时喜欢用深色极简风格的界面设计", source="text")
    assert any("深色极简风格" in m.content for m in mem_store.list_memories())


@pytest.mark.asyncio
async def test_streaming_orchestrator_emits_sentences(tmp_path: Path):
    cfg_mgr = ConfigManager(path=tmp_path / "config.json")
    mem_store = MemoryStore(db_path=tmp_path / "stream.db")

    async def on_event(etype, payload):
        pass

    wm = WorkerManager(config_manager=cfg_mgr, on_event=on_event, memory_store=mem_store)
    orch = OrchestratorAgent(config_manager=cfg_mgr, memory_store=mem_store, worker_manager=wm)

    tokens = []
    sentences = []

    async def on_tok(t: str):
        tokens.append(t)

    async def on_sent(s: str):
        sentences.append(s)

    _, reply = await orch.handle_user_message_streaming(
        "查看当前后台任务进度", source="voice", on_token=on_tok, on_sentence=on_sent
    )
    assert reply.content
    assert len(tokens) >= 1
    assert len(sentences) >= 1


@pytest.mark.asyncio
async def test_streaming_process_handles_over_64kb_line(tmp_path: Path):
    import sys
    from app.agents.adapters.cli_adapters import _run_streaming_process

    logs = []
    progress = []

    async def on_log(line: str):
        logs.append(line)

    async def on_progress(summary: str):
        progress.append(summary)

    # Emit a single stdout line > 120 KiB (well above asyncio's default 64 KiB StreamReader limit)
    script = "import json; print(json.dumps({'type':'result','result':'OK_' + 'x'*130000}))"
    result = await _run_streaming_process(
        args=[sys.executable, "-c", script],
        cwd=str(tmp_path),
        on_log=on_log,
        on_progress=on_progress,
        cancel_event=asyncio.Event(),
        parse_claude_stream_json=True,
    )
    assert result.startswith("OK_")
    assert len(result) == 130003


def test_standby_far_field_gain_separation():
    import numpy as np
    from app.voice.pipeline import VoicePipeline

    # Quiet distant speech (~0.008 RMS)
    quiet = np.full(1600, 0.008, dtype=np.float32)
    pre_agc, agc = VoicePipeline._apply_far_field_gain(quiet, manual_gain=1.0, agc_enabled=True)
    pre_rms = float(np.sqrt(np.mean(pre_agc * pre_agc)))
    agc_rms = float(np.sqrt(np.mean(agc * agc)))
    # pre_agc stays at original level (won't falsely trigger VAD/barge-in), while agc boosts for KWS/ASR
    assert pre_rms < 0.015
    assert agc_rms > pre_rms * 2.0


def test_offline_chimes_and_dismiss_commands():
    from app.voice.chimes import build_chime_waveform
    from app.main import (
        POLITE_DISMISS_PHRASES,
        SILENT_DISMISS_PHRASES,
        _match_short_voice_command,
    )

    for kind in ("wake", "listen_end", "call_start", "call_end", "dismiss", "task_done"):
        wave = build_chime_waveform(kind, volume=0.3)
        assert wave.size > 1000
        assert float(abs(wave).max()) <= 0.96

    # Short dismiss phrases must trigger cleanly
    assert _match_short_voice_command("退下吧", POLITE_DISMISS_PHRASES)
    assert _match_short_voice_command("好了，没事了。", POLITE_DISMISS_PHRASES)
    assert _match_short_voice_command("闭嘴！", SILENT_DISMISS_PHRASES)
    assert _match_short_voice_command("先休息吧", POLITE_DISMISS_PHRASES)
    # Long task requests mentioning "休息" must NOT falsely trigger dismiss
    assert not _match_short_voice_command(
        "帮我在桌面写一个番茄钟和休息倒计时网页应用", POLITE_DISMISS_PHRASES
    )
