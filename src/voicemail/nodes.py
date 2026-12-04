import base64
from pathlib import Path

from langchain_core.messages import HumanMessage
from langchain_core.prompts import PromptTemplate

from shared.llm import get_llm
from shared.logger import get_logger
from voicemail.contacts import CONTACTS_DB, make_default_email
from voicemail.state import AudioExtraction, CritiqueResult, EmailDraft, VoiceMailState

logger = get_logger()

# Gemini가 지원하는 오디오 형식
AUDIO_MIME_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mp3",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".aiff": "audio/aiff",
}


# 오디오 분석 & 엔티티 추출
def process_audio(state: VoiceMailState) -> dict:
    """음성 파일을 Gemini에 직접 전달하여 전사 원문, 수신자, 메일 초안을 추출합니다."""
    audio_path = Path(state["audio_path"])
    mime_type = AUDIO_MIME_TYPES.get(audio_path.suffix.lower())
    if mime_type is None:
        raise ValueError(f"지원하지 않는 오디오 형식입니다: {audio_path.suffix}")

    # 오디오 바이너리를 base64 문자열로 인코딩합니다.
    audio_b64 = base64.b64encode(audio_path.read_bytes()).decode("utf-8")

    instruction=(
        "당신은 비즈니스 비서입니다. 다음 음성 메모를 듣고 아래 작업을 수행하세요.\n"
        "1. 음성 메일을 그대로 받아 적은 전사 원문을 작성하세요.\n"
        "2. 메일을 받을 사람의 이름을 직함 없이 추출하세요.\n"
        "3. 수신자 이메일 주소나 마감 기한이 언급되었다면 추출하세요.\n"
        "4. 용건을 바탕으로 정중한 비즈니스 메일 제목과 본문을 작성하세요.\n"
    )

    # 텍스트 지시문과 오디오를 하나의 멀티 모달 메시지로 묶습니다.
    message = HumanMessage(content=[
        {"type": "text", "text": instruction},
        {"type": "audio", "base64": audio_b64, "mime_type": mime_type},
    ])

    structured_llm = get_llm().with_structured_output(AudioExtraction)
    result: AudioExtraction = structured_llm.invoke([message])

    logger.info("[process_audio] 수신자=%s, 이메일=%s, 기한=%s", result.recipient_name, result.mentioned_email, result.deadline)
    return {
        "transcript": result.transcript,
        "recipient_name": result.recipient_name,
        "mentioned_email": result.mentioned_email,
        "deadline": result.deadline,
        "subject": result.subject,
        "body": result.body,
    }

# 주소록 조회 및 자동 동기화
def sync_contacts(state: VoiceMailState) -> dict:
    """주소록에서 수신자 이메일을 찾고, 없거나 새 이메일이 언급되면 주소록을 갱신합니다"""
    name = state["recipient_name"]
    mentioned = state.get("mentioned_email")

    if mentioned:
        # 음성에서 이메일이 언급됨 -> 신규 등록 또는 기존 연락처 갱신
        email = mentioned
        action = "갱신" if name in CONTACTS_DB else "신규 등록"
    elif name in CONTACTS_DB:
        # 주소록에 있음 -> 기존 이메일 바인딩
        email = CONTACTS_DB[name]
        action = "기존 연락처 매칭"
    else:
        # 둘 다 없음 -> 기본 이메일 규칙 적용 후 신규 등록
        email = make_default_email(name)
        action = "기본 규칙으로 신규 등록"

    CONTACTS_DB[name] = email # 전역 주소록 갱신 (다음 요청에서도 사용)

    logger.info("[sync_contacts] %s -> %s (%s)", name, email, action)
    return {
        "recipient_email": email,
        "contacts": dict(CONTACTS_DB), # 현재 주소록 스냅샷을 상태에 기록
    }


# 비즈니스 품질 검수 (Critic)
CRITIQUE_PROMPT = PromptTemplate.from_template(
    "당신은 비즈니스 메일 품질 검수관입니다.\n"
    "다음 메일 초안을 평가 기준에 따라 1~5점으로 엄격하게 채점하세요.\n"
    "[평가 기준]\n"
    "- 공손하고 격식 있는 어조인가\n"
    "- 요청 사항이 간결하고 명확한가\n"
    "- 마감 기한이 명시되어 있는가 (원문 기한: {deadline})\n\n"
    "[메일 초안]\n"
    "수신자: {recipient_name}\n"
    "제목: {subject}\n"
    "본문:\n{body}"
)


def critique_draft(state: VoiceMailState) -> dict:
    """메일 초안을 비즈니스 규칙으로 1~5점 평가하고 피드백을 남깁니다."""
    chain = CRITIQUE_PROMPT | get_llm().with_structured_output(CritiqueResult)
    result: CritiqueResult = chain.invoke({
        "deadline": state.get("deadline") or "언급 없음",
        "recipient_name": state["recipient_name"],
        "subject": state["subject"],
        "body": state["body"],
    })

    logger.info("[critique_draft] %d점 (보완 %d회차) - %s", result.score, state.get("iteration_count", 0), result.feedback)
    return {"quality_score": result.score, "feedback": result.feedback}


# 초안 보완
REFINE_PROMPT = PromptTemplate.from_template(
    "이전 메일 초안에 대해 다음과 같은 수정 요청이 접수되었습니다:\n"
    "'{feedback}'\n\n"
    "해당 지적 사항을 반드시 개선하여 메일 제목과 본문을 다시 작성하세요.\n"
    "마감 기한: {deadline}\n"
    "[이전 초안]\n"
    "제목: {subject}\n"
    "본문:\n{body}"
)


def refine_draft(state: VoiceMailState) -> dict:
    """검수 피드백을 반영해 초안을 다시 작성하고 iteration_count를 1 증가시킵니다."""
    chain = REFINE_PROMPT | get_llm().with_structured_output(EmailDraft)
    result: EmailDraft = chain.invoke({
        "feedback": state["feedback"],
        "deadline": state.get("deadline") or "언급 없음",
        "subject": state["subject"],
        "body": state["body"],
    })

    next_count = state.get("iteration_count", 0) + 1
    logger.info("[refine_draft] %d회차 보완 완료", next_count)
    return {"subject": result.subject, "body": result.body, "iteration_count": next_count}


# 메일 발송
def send_email(state: VoiceMailState) -> dict:
    """최종 메일을 콘솔에 로깅하고 발송 완료 상태를 기록합니다. (실제 발송은 하지 않음)"""
    logger.info(
        "[send_email] 메일 발송\n  To: %s <%s>\n  Subject: %s\n\n%s",
        state["recipient_name"], state["recipient_email"], state["subject"], state["body"],
    )
    return {"send_status": f"SENT: {state['recipient_email']} ({state.get('quality_score')}점)"}
