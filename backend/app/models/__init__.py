"""Import every model so SQLAlchemy metadata is complete."""

from app.models.base import Base, TimestampMixin, utcnow
from app.models.catalog import (
    ExamType,
    Language,
    LearningObjective,
    Level,
    Topic,
    TopicRelation,
)
from app.models.exercise import AnswerKey, Exercise, ExerciseItem
from app.models.learning import Attempt, ErrorRecord, ReviewSchedule, StudySession, TopicProgress
from app.models.lesson import Lesson, TopicExplanation
from app.models.listening import ListeningPlay
from app.models.mock_exam import MockExam
from app.models.rephrasing import RephrasingStructure
from app.models.speaking import SpeakingEvaluation, SpeakingSubmission, SpeakingTask
from app.models.transcription import TranscriptionJob
from app.models.user import User
from app.models.vocabulary import VocabularyCloze, VocabularyEntry, VocabularyState
from app.models.writing import WritingEvaluation, WritingSubmission, WritingTask

__all__ = [
    "Base",
    "TimestampMixin",
    "utcnow",
    "Language",
    "Level",
    "ExamType",
    "LearningObjective",
    "Topic",
    "TopicRelation",
    "User",
    "Exercise",
    "ExerciseItem",
    "AnswerKey",
    "ListeningPlay",
    "Lesson",
    "TopicExplanation",
    "MockExam",
    "RephrasingStructure",
    "StudySession",
    "Attempt",
    "ErrorRecord",
    "TopicProgress",
    "ReviewSchedule",
    "WritingTask",
    "WritingSubmission",
    "WritingEvaluation",
    "SpeakingTask",
    "SpeakingSubmission",
    "SpeakingEvaluation",
    "TranscriptionJob",
    "VocabularyEntry",
    "VocabularyState",
    "VocabularyCloze",
]
