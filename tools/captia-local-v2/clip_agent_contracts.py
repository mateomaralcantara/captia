"""Inputs and outputs for local clip analysis and human-reviewed production."""
from typing import Any, Mapping, Protocol, TypedDict


class ClipAgentRequest(TypedDict):
    media_id: str
    sha256: str
    artifacts: Mapping[str, str]
    parameters: Mapping[str, Any]


class ClipAgentResult(TypedDict):
    media_id: str
    sha256: str
    status: str
    artifacts: Mapping[str, str]
    evidence: list[str]
    warnings: list[str]


class ClipAgent(Protocol):
    def __call__(self, request: ClipAgentRequest) -> ClipAgentResult: ...


STAGES = {
    'transcription': {'engine': 'Clipper/Whisper', 'inputs': ['media'], 'outputs': ['timed_transcript']},
    'highlights': {'engine': 'Harness/Ollama', 'inputs': ['timed_transcript'], 'outputs': ['ranked_intervals']},
    'segmentation': {'engine': 'FFmpeg', 'inputs': ['media', 'ranked_intervals'], 'outputs': ['segments']},
    'subtitles': {'engine': 'Clipper', 'inputs': ['timed_transcript', 'segments'], 'outputs': ['srt']},
    'potential': {'engine': 'Harness/Ollama', 'inputs': ['timed_transcript', 'ranked_intervals'], 'outputs': ['editorial_assessment']},
    'vertical': {'engine': 'FFmpeg', 'inputs': ['segments'], 'outputs': ['vertical_renders']},
    'quality': {'engine': 'FFprobe/Harness', 'inputs': ['vertical_renders', 'srt'], 'outputs': ['quality_report']},
    'distribution': {'engine': 'Publisher', 'inputs': ['quality_report', 'approved_media_ids'], 'outputs': ['draft'],
                     'human_approval_required': True},
}
