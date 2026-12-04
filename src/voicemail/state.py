from typing import TypedDict
from pydantic import BaseModel, Field

class VoiceMailState(TypedDict):
    audio_path: str          # 입력: 음성 파일 경로
    transcript: str          # process_audio: 전사 원문
    recipient_name: str      # process_audio: 수신자 이름
    recipient_email: str     # sync_contacts: 주소록에서 찾았거나 새로 등록한 이메일
    subject: str             # 메일 제목
    body: str                # 메일 본문
    contacts: dict[str, str] # sync_contacts: 갱신된 주소록 {이름: 이메일}
    quality_score: int       # critique_draft: 1~5점
    feedback: str            # critique_draft: 수정 피드백
    iteration_count: int     # refine_draft: 1씩 증가
    send_status: str         # send_email: 발송 완료 메시지
    mentioned_email: str
    deadline: str


# LLM 구조화 출력 스키마
class AudioExtraction(BaseModel):
    """process_audio 노드에서 음성 메모로부터 추출할 정보"""
    transcript: str = Field(description="음성 메모의 전사 원문")
    recipient_name: str = Field(description="메일 수신자 이름 (직함 제외)")
    mentioned_email: str | None = Field(default=None, description="음성에서 직접 언급된 수신자 이메일 주소. 없으면 null")
    deadline: str | None = Field(default=None, description="언급된 마감 기한. 없으면 null")
    subject: str = Field(description="비즈니스 메일 제목")
    body: str = Field(description="비즈니스 메일 본문")


class EmailDraft(BaseModel):
    """refine_draft 노드에서 다시 작성한 메일 초안"""
    subject: str = Field(description="수정된 메일 제목")
    body: str = Field(description="수정된 메일 본문")


class CritiqueResult(BaseModel):
    """critique_draft 노드의 품질 평가 결과"""
    score: int = Field(ge=1, le=5, description="비즈니스 메일 품질 점수 (1~5)")
    feedback: str = Field(description="점수의 근거와 구체적인 개선 사항")
    