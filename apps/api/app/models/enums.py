from enum import StrEnum


class EnrichmentStatus(StrEnum):
    PENDING = "PENDING"
    ENRICHING = "ENRICHING"
    DONE = "DONE"
    FAILED = "FAILED"


class BudgetSignal(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNKNOWN = "UNKNOWN"


class AiBudgetSignal(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNKNOWN = "UNKNOWN"


class DataOrigin(StrEnum):
    MANUAL = "MANUAL"
    IMPORTED = "IMPORTED"
    WEBSITE = "WEBSITE"
    LINKEDIN = "LINKEDIN"
    CAREERS = "CAREERS"
    NEWS = "NEWS"
    AI = "AI"
    LLM_RECOVERY = "LLM_RECOVERY"


class ImportStatus(StrEnum):
    PREVIEWED = "PREVIEWED"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"


class ImportRowClassification(StrEnum):
    VALID = "VALID"
    INVALID = "INVALID"
    DUPLICATE = "DUPLICATE"


class PromptOrigin(StrEnum):
    SYSTEM_SEED = "SYSTEM_SEED"
    USER_EDIT = "USER_EDIT"
    SYSTEM_RESET_COPY = "SYSTEM_RESET_COPY"


class JobType(StrEnum):
    INITIAL = "INITIAL"
    SOURCE_RETRY = "SOURCE_RETRY"
    AI_RETRY = "AI_RETRY"


class SourceType(StrEnum):
    WEBSITE = "WEBSITE"
    LINKEDIN = "LINKEDIN"
    CAREERS = "CAREERS"
    NEWS = "NEWS"


class SourceStatus(StrEnum):
    WAITING = "WAITING"
    CRAWLING = "CRAWLING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class SourceUsage(StrEnum):
    COLLECTED = "COLLECTED"
    RETRIED = "RETRIED"
    REUSED = "REUSED"


class AnalysisTrigger(StrEnum):
    INITIAL = "INITIAL"
    AUTOMATIC_RETRY = "AUTOMATIC_RETRY"
    MANUAL_AI_RETRY = "MANUAL_AI_RETRY"
    SOURCE_RETRY = "SOURCE_RETRY"


class AnalysisStatus(StrEnum):
    WAITING = "WAITING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class RetryOutcome(StrEnum):
    NO_CHANGE = "NO_CHANGE"


class OpportunityType(StrEnum):
    STAFF_AUG = "STAFF_AUG"
    AI_PLATFORM = "AI_PLATFORM"
    PROJECT_BASED = "PROJECT_BASED"
    SOLUTION_PARTNER = "SOLUTION_PARTNER"
