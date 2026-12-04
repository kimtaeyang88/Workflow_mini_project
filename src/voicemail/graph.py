from langgraph.graph import END, START, StateGraph
from voicemail.nodes import critique_draft, process_audio, refine_draft, send_email, sync_contacts
from voicemail.state import VoiceMailState

QUALITY_THRESHOLD = 4 # 이 점수 이상이면 발송
MAX_ITERATIONS = 2


# 품질 검수 후 분기 라우터
def route_after_critique(state: VoiceMailState) -> str:
    """품질 점수와 보완 횟수를 보고 다음 노드를 결정합니다."""
    score = state.get("quality_score", 0)
    count = state.get("iteration_count", 0)

    if score >= QUALITY_THRESHOLD or count >= MAX_ITERATIONS:
        return "send"
    return "refine"


def build_graph() -> StateGraph:
    """음성 메일 자동화 워크플로우를 조립합니다. (compile은 main.py에서 checkpointer와 함께)"""
    builder = StateGraph(VoiceMailState)

    # 노드 등록
    builder.add_node("process_audio", process_audio)
    builder.add_node("sync_contacts", sync_contacts)
    builder.add_node("critique_draft", critique_draft)
    builder.add_node("refine_draft", refine_draft)
    builder.add_node("send_email", send_email)

    # 고정 흐름: 오디오 분석 -> 주소록 동기화 -> 품질 검수
    builder.add_edge(START, "process_audio")
    builder.add_edge("process_audio", "sync_contacts")
    builder.add_edge("sync_contacts", "critique_draft")

    # 조건부 분기: 통과하면 발송, 아니면 보완
    builder.add_conditional_edges(
        "critique_draft",
        route_after_critique, 
        {
            "send": "send_email",
            "refine": "refine_draft"
        },
    )

    # Self-Correction 루프: 보완 후 다시 검수
    builder.add_edge("refine_draft", "critique_draft")
    builder.add_edge("send_email", END)

    return builder