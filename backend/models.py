from datetime import datetime, timezone
from typing import Annotated, Literal, NotRequired
from uuid import uuid4
from typing_extensions import TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
Provider = Literal["codex", "agy", "mock"]
Role = Literal["story", "audio", "visual", "quality"]
Track = Literal["V1", "V2", "V3", "V4", "A1", "A2", "A3", "A4", "A5"]
Effect = Literal[
    "none",
    "zoom-in",
    "zoom-out",
    "pan-left",
    "pan-right",
    "pan-up",
    "pan-down",
    "shake",
    "fade",
    "blur",
    "vignette",
    "bright",
    "warm",
    "flashback",
    "dream",
    "horror",
]
Category = Literal[
    "narration",
    "dialogue",
    "ambience",
    "sound-effects",
    "music",
    "characters",
    "expressions",
    "facial-expressions",
    "mouth-sprites",
    "scenes",
    "backgrounds",
    "illustrations",
    "props",
    "overlays",
    "effects",
    "thumbnails",
    "compositions",
    "mixes",
    "exports",
]


def uid():
    return uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", validate_assignment=True, allow_inf_nan=False
    )


class ChapterRef(Model):
    id: Id = Field(default_factory=uid)
    title: str = Field(min_length=1, max_length=200)


class Project(Model):
    schema_version: Literal[1] = 1
    id: Id = Field(default_factory=uid)
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["OneShot", "Series"] = "OneShot"
    language: str = "Tiếng Việt"
    created: str = Field(default_factory=now)
    chapters: list[ChapterRef] = Field(min_length=1)
    scene_count: int = Field(0, ge=0)
    cover_path: str = ""


HeadPose = Literal[
    "",
    "front",
    "three_quarter_left",
    "three_quarter_right",
    "downward_three_quarter",
    "profile_left",
    "profile_right",
    "unsupported_pose",
]
ExpressionState = Literal[
    "",
    "neutral",
    "fear",
    "concern",
    "sadness",
    "pleading",
    "anger",
    "determination",
    "suspicion",
    "urgency",
    "surprise",
    "disbelief",
    "relief",
    "warmth",
]


class ExpressionKeyframe(Model):
    time_s: float = Field(0.0, ge=0.0, le=3600.0)
    state: ExpressionState = "neutral"
    intensity: float = Field(0.6, ge=0.0, le=1.0)


class AnimationProfile(Model):
    version: str = Field("v3-layered-facial-rig", min_length=1, max_length=80)
    method: Literal[
        "layered_facial_rig",
        "sprite_expression",
        "character_sprite",
        "procedural_benchmark_only",
    ] = "layered_facial_rig"
    forbid_procedural_fallback: bool = True
    enable_blink: bool = True
    enable_micro_expression: bool = True
    enable_jaw_deformation: bool = True
    enable_camera_shift_breathing: bool = False
    mouth_sprite_dir: str = Field("", max_length=500)
    style_id: str = Field("", max_length=80)


ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
}

ContentType = Literal[
    "story", "explainer", "documentary", "product", "short", "visual_only"
]
InputMode = Literal["idea", "script", "educational_brief", "visual_only"]
AspectRatio = Literal["16:9", "9:16", "1:1", "custom"]
NarrationMode = Literal["narrator", "dialogue", "mixed", "none"]
AnimationMode = Literal["off", "camera", "character"]
VisualStylePreset = Literal[
    "auto",
    "illustrated_2d",
    "cinematic_realistic",
    "anime",
    "editorial_infographic",
    "minimal_motion",
    "custom",
]


class Metadata(Model):
    genre: str = ""
    additional_genres: list[str] = []
    idea: str = ""
    perspective: str = ""
    style: str = ""
    audience: str = ""
    target_minutes: float = Field(2, gt=0, le=600)
    target_duration_sec: int = Field(0, ge=0, le=36000)
    estimated_chapters: int = Field(1, ge=1, le=2000)
    tone: str = ""
    ending: str = ""
    restrictions: str = ""
    instructions: str = ""
    content_type: ContentType = "story"
    input_mode: InputMode = "script"
    aspect_ratio: AspectRatio = "16:9"
    narration_mode: NarrationMode = "narrator"
    animation_mode: AnimationMode = "camera"
    visual_style_preset: VisualStylePreset = "auto"
    visual_style: str = ""
    style_id: str = Field("", max_length=80)
    animation_profile: AnimationProfile = Field(default_factory=AnimationProfile)
    image_provider: Literal["auto", "codex", "agy", "flow"] = "auto"
    pacing: Literal["slow", "balanced", "fast"] = "balanced"
    speech_provider: Literal["auto", "local", "free-tts", "piper", "vieneu"] = "auto"
    visual_quality: str = Field("", max_length=500)
    level: Literal["illustrated", "motion", "cinematic"] = "illustrated"


def resolve_production_profile(content: "Content", cid: str = "") -> dict[str, object]:
    """Resolve effective adaptive production settings without mutating legacy workspaces."""
    m = content.metadata
    w, h = content.render.width, content.render.height
    ratio = m.aspect_ratio
    if ratio == "16:9" and (w, h) != (1920, 1080):
        if w < h:
            ratio = "9:16"
        elif w == h:
            ratio = "1:1"
        elif round(w / max(1, h), 2) != round(16 / 9, 2):
            ratio = "custom"
    ch = content.chapters.get(cid) if cid else (next(iter(content.chapters.values()), None))
    has_dialogue = bool(ch and any(l.kind == "dialogue" for s in ch.segments for l in s.lines))
    has_lines = bool(ch and any(s.lines for s in ch.segments))
    narration = m.narration_mode
    if narration == "narrator" and has_dialogue:
        narration = "mixed"
    if m.content_type == "visual_only":
        narration = "none"
    animation = m.animation_mode
    if m.content_type in ("explainer", "documentary") and animation == "character":
        animation = "camera"
    if (
        ch
        and m.animation_mode == "camera"
        and m.content_type not in ("explainer", "documentary", "visual_only")
        and any(sh.mouth_animation_enabled or sh.eye_anchor for sh in ch.storyboard)
    ):
        # Preserve legacy story workspaces that authored explicit character animation shots.
        animation = "character"
    target_sec = m.target_duration_sec or int(round(m.target_minutes * 60))
    return {
        "content_type": m.content_type,
        "input_mode": m.input_mode,
        "aspect_ratio": ratio,
        "width": w,
        "height": h,
        "narration_mode": narration,
        "uses_speech": narration != "none",
        "has_lines": has_lines,
        "animation_mode": animation,
        "uses_character_animation": animation == "character",
        "visual_style_preset": m.visual_style_preset,
        "style_id": m.style_id,
        "target_duration_sec": target_sec,
    }


class Profile(Model):
    id: Id = Field(default_factory=uid)
    name: str = Field(min_length=1)
    aliases: list[str] = []
    traits: dict[str, str] = {}
    state: dict[str, str] = {}
    references: list[Id] = []


class Memory(Model):
    entries: dict[str, str] = {}


CueChoice = Literal["", "cười", "thở dài", "hắng giọng"]
TimbreChoice = Literal["", "dark_presence", "intimate"]


class PhraseDirection(Model):
    text: str = Field(min_length=1, max_length=2000)
    emotion: str = Field("", max_length=120)
    intensity: float = Field(0.5, ge=0.0, le=1.0)
    narrative_purpose: str = Field("", max_length=300)
    emphasis: list[str] = Field(default_factory=list, max_length=16)
    delivery: str = Field("", max_length=400)
    cue: CueChoice = ""
    cue_isolated: bool = False
    speaking_rate: float = Field(1.0, ge=0.80, le=1.25)
    pause_before_ms: int = Field(0, ge=0, le=10000)
    pause_after_ms: int = Field(220, ge=0, le=10000)
    gain_db: float = Field(0.0, ge=-6.0, le=6.0)
    temperature: float | None = Field(None, ge=0.1, le=1.5)
    top_p: float | None = Field(None, ge=0.1, le=1.0)
    top_k: int | None = Field(None, ge=1, le=200)
    repetition_penalty: float | None = Field(None, ge=1.0, le=2.0)
    seed: int | None = Field(None, ge=0, le=2_147_483_647)
    timbre: TimbreChoice = ""


class VoiceDirection(Model):
    emotion: str = Field("", max_length=120)
    intensity: float = Field(0.5, ge=0.0, le=1.0)
    narrative_purpose: str = Field("", max_length=300)
    delivery: str = Field("", max_length=500)
    emphasis: list[str] = Field(default_factory=list, max_length=16)
    cue: CueChoice = ""
    cue_isolated: bool = False
    speaking_rate: float = Field(1.0, ge=0.80, le=1.25)
    pause_before_ms: int = Field(0, ge=0, le=10000)
    pause_after_ms: int | None = Field(None, ge=0, le=10000)
    gain_db: float = Field(0.0, ge=-6.0, le=6.0)
    voice_reference: str = Field("", max_length=120)
    phoneme_overrides: dict[str, str] = Field(default_factory=dict)
    takes: int = Field(1, ge=1, le=5)
    selected_take: int | None = Field(None, ge=1, le=5)
    temperature: float | None = Field(None, ge=0.1, le=1.5)
    top_p: float | None = Field(None, ge=0.1, le=1.0)
    top_k: int | None = Field(None, ge=1, le=200)
    repetition_penalty: float | None = Field(None, ge=1.0, le=2.0)
    timbre: TimbreChoice = ""
    phrases: list[PhraseDirection] = Field(default_factory=list, max_length=32)


DialogueSource = Literal[
    "",
    "narration",
    "on_screen_dialogue",
    "off_screen_dialogue",
    "internal_thought",
    "supernatural_impersonation",
    "illusory_visual_performance",
]
AudioPerspective = Literal[
    "",
    "center",
    "room_close",
    "room_door_left",
    "room_bed_right",
    "outside_distant",
    "bolt_resonance",
]


class Line(Model):
    id: Id = Field(default_factory=uid)
    kind: Literal["narration", "dialogue"] = "narration"
    speaker: str = "narrator"
    actual_speaker: str = ""
    apparent_speaker: str = ""
    listener: str = ""
    dialogue_source: DialogueSource = ""
    text: str = Field(min_length=1)
    emotion: str = ""
    pause_before_ms: int = Field(0, ge=0, le=30000)
    speed: float | None = Field(None, ge=0.5, le=2)
    pause_ms: int = Field(250, ge=0, le=60000)
    direction: VoiceDirection | None = None


class Beat(Model):
    id: Id = Field(default_factory=uid)
    purpose: str
    line_ids: list[Id] = []


class Segment(Model):
    id: Id = Field(default_factory=uid)
    title: str
    stage: str = "Mở đầu"
    manuscript: str = ""
    lines: list[Line] = []
    beats: list[Beat] = []
    characters: list[Id] = []
    backgrounds: list[Id] = []
    emotion: str = ""
    time: str = ""
    weather: str = ""
    estimated_ms: int = Field(5000, ge=1)
    audio_cues: str = ""
    visual_cues: str = ""
    start_state: str = ""
    end_state: str = ""


class Voice(Model):
    vieneu_voice: str = ""
    name: str = "Kore"
    style: str = ""
    speed: float = Field(1, ge=0.5, le=2)


class Asset(Model):
    id: Id = Field(default_factory=uid)
    title: str
    path: str
    category: Category
    kind: Literal["audio", "image", "video"]
    duration_ms: int = Field(0, ge=0)
    sha256: str
    source: str
    license: str = ""
    chapter_id: str = ""
    segment_id: str = ""
    line_id: str = ""
    deps: dict[str, str] = {}
    parameters: dict = {}
    created: str = Field(default_factory=now)


class Shot(Model):
    beat_id: str = ""
    line_id: str = ""
    word_offset: int | None = Field(None, ge=0)
    offset_ms: int | None = Field(None, ge=0)
    timing: Literal["estimated", "line", "word", "manual"] = "estimated"
    references: list[Id] = []
    method: Literal["static", "motion", "video"] = "motion"
    id: Id = Field(default_factory=uid)
    segment_id: Id
    description: str = ""
    prompt: str = ""
    narrative_purpose: str = ""
    visible_characters: list[str] = Field(default_factory=list)
    active_speaker: str = ""
    apparent_speaker: str = ""
    focus_subject: str = ""
    framing: str = ""
    camera_angle: str = ""
    speaker_focus_x: float | None = Field(None, ge=0.0, le=1.0)
    speaker_focus_y: float | None = Field(None, ge=0.0, le=1.0)
    anticipation_ms: int = Field(0, ge=0, le=10000)
    reaction_hold_ms: int = Field(0, ge=0, le=10000)
    mouth_animation_enabled: bool = False
    mouth_anchor: dict[str, float] | None = None
    eye_anchor: dict[str, float] | None = None
    brow_anchor: dict[str, float] | None = None
    jaw_anchor: dict[str, float] | None = None
    listener_eye_anchor: dict[str, float] | None = None
    character_id: str = ""
    animation_profile_version: str = ""
    resting_mouth_state: Literal["closed", "source_open_needs_plate"] = "closed"
    shot_facing: Literal["", "left", "right", "front"] = ""
    head_pose: HeadPose = ""
    expression_state: ExpressionState = ""
    expression_intensity: float = Field(0.6, ge=0.0, le=1.0)
    expression_keyframes: list[ExpressionKeyframe] = Field(default_factory=list)
    occlusion_config: dict[str, object] | None = None
    listener_acting: dict[str, object] | None = None
    emotion_valence: float = Field(0.0, ge=-1.0, le=1.0)
    focus_lighting_strength: float = Field(0.0, ge=0.0, le=0.5)
    asset_id: str = ""
    effect: Effect = "zoom-in"
    duration_ms: int = Field(5000, ge=1, le=86400000)


class CameraKeyframe(Model):
    time_ms: int = Field(ge=0, le=86400000)
    zoom: float = Field(1, ge=1, le=4)
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.5, ge=0, le=1)


class Clip(Model):
    id: Id = Field(default_factory=uid)
    track: Track
    asset_id: str = ""
    segment_id: str = ""
    line_id: str = ""
    shot_id: str = ""
    start_ms: int = Field(0, ge=0, le=86400000)
    duration_ms: int = Field(ge=1, le=86400000)
    source_in_ms: int = Field(0, ge=0)
    effect: Effect = "none"
    transition: Literal["none", "crossfade"] = "none"
    transition_ms: int = Field(400, ge=1, le=10000)
    keyframes: list[CameraKeyframe] = Field(default_factory=list, max_length=32)
    volume: float = Field(1, ge=0, le=4)
    speed: float = Field(1, ge=0.5, le=2)
    fade_in_ms: int = Field(0, ge=0)
    fade_out_ms: int = Field(0, ge=0)
    loop: bool = False
    enabled: bool = True
    text: str = ""
    caption_source: Literal["estimated", "espeak", "whisper", "visual_title"] = "estimated"
    caption_uncertain: bool = False
    caption_basis: str = ""
    cue_line_id: str = ""
    cue_offset_ms: int = Field(0, ge=0)
    manual_timing: bool = False
    subtitle_position: Literal["top", "middle", "bottom"] = "bottom"
    pan: float = Field(0.0, ge=-1.0, le=1.0)
    perspective: AudioPerspective = ""
    j_cut_ms: int = Field(0, ge=0, le=5000)
    l_cut_ms: int = Field(0, ge=0, le=5000)
    active_speaker: str = ""
    focus_subject: str = ""
    x: float = Field(0, ge=0, le=1)
    y: float = Field(0, ge=0, le=1)
    scale: float = Field(1, gt=0, le=1)


class Timeline(Model):
    schema_version: Literal[1] = 1
    clips: list[Clip] = []
    muted: list[Track] = []
    timing_hash: str = ""
    normalize: bool = False
    duck: bool = False
    ending_hold_ms: int = Field(0, ge=0, le=15000)


class RenderSettings(Model):
    width: int = Field(1920, ge=160, le=3840, multiple_of=2)
    height: int = Field(1080, ge=90, le=3840, multiple_of=2)
    fps: int = Field(30, ge=1, le=60)
    crf: int = Field(20, ge=12, le=35)


class Chapter(Model):
    manuscript: str = ""
    outline: str = ""
    style: str = ""
    segments: list[Segment] = []
    storyboard: list[Shot] = []
    audio_plan: str = ""
    timeline: Timeline = Field(default_factory=Timeline)

    @model_validator(mode="after")
    def unique_ids(self):
        for ids in (
            [s.id for s in self.segments],
            [l.id for s in self.segments for l in s.lines],
            [s.id for s in self.storyboard],
            [b.id for s in self.segments for b in s.beats],
            [c.id for c in self.timeline.clips],
        ):
            if len(ids) != len(set(ids)):
                raise ValueError("Trùng mã định danh trong chương.")
        for seg in self.segments:
            line_ids = {line.id for line in seg.lines}
            if any(not set(b.line_ids) <= line_ids for b in seg.beats):
                raise ValueError(
                    "Nhịp truyện tham chiếu lời đọc không thuộc phân đoạn."
                )
            for shot in (sh for sh in self.storyboard if sh.segment_id == seg.id):
                if (shot.line_id and shot.line_id not in line_ids) or (
                    shot.beat_id and shot.beat_id not in {b.id for b in seg.beats}
                ):
                    raise ValueError("Mốc cảnh quay không thuộc phân đoạn.")
        return self


class FlowRequestRecord(TypedDict):
    id: Id
    target: Annotated[list[str], Field(min_length=6, max_length=6)]
    title: str
    status: Literal["pending", "accepted", "rejected"]
    estimate: Annotated[int, Field(ge=0)]
    actual: Annotated[int, Field(ge=0)] | None
    prompt: str
    references: list[Id]
    deps: dict[str, str]
    asset_id: str
    attempt: Annotated[int, Field(ge=1)]
    style_id: NotRequired[str]
    style_negative_version: NotRequired[str]
    reference_provenance: NotRequired[list[dict[str, str]]]


class Production(Model):
    manual_balance: int | None = Field(None, ge=0)
    balance_baseline: int = Field(0, ge=0)
    limits: dict[str, int] = {"credits": 0, "images": 20, "motion": 0, "attempts": 2}
    requests: list[FlowRequestRecord] = []
    native_attempts: dict[str, int] = {}


class Content(Model):
    production: Production = Field(default_factory=Production)
    metadata: Metadata = Field(default_factory=Metadata)
    characters: list[Profile] = []
    backgrounds: list[Profile] = []
    bible: Memory = Field(default_factory=Memory)
    state: Memory = Field(default_factory=Memory)
    voices: dict[str, Voice] = {}
    render: RenderSettings = Field(default_factory=RenderSettings)
    chapters: dict[Id, Chapter]
    assets: list[Asset] = []


class Session(Model):
    project_id: Id
    module: Role
    provider: Literal["codex", "agy", "gemini", "mock"]
    model: str = ""
    thread_id: str = ""
    created: str = Field(default_factory=now)
    last_activity: str = Field(default_factory=now)
    status: Literal["new", "active", "expired"] = "new"
    usage: dict = {}


class ClipEdit(Model):
    clip_id: Id
    start_ms: int | None = Field(None, ge=0, le=86400000)
    duration_ms: int | None = Field(None, ge=1, le=86400000)
    volume: float | None = Field(None, ge=0, le=4)
    effect: Effect | None = None
    enabled: bool | None = None
    asset_id: Id | None = None


class AudioCue(Model):
    segment_id: Id
    line_id: str = ""
    track: Literal["A3", "A4", "A5"]
    description: str
    asset_id: str = ""
    offset_ms: int = Field(0, ge=0)
    duration_ms: int = Field(1000, ge=1, le=86400000)
    volume: float = Field(0.35, ge=0, le=4)
    fade_in_ms: int = Field(0, ge=0)
    fade_out_ms: int = Field(0, ge=0)
    loop: bool = False


class Proposal(Model):
    reply: str
    clip_edits: list[ClipEdit] | None = None
    audio_events: list[AudioCue] | None = None
    voices: dict[Id, Voice] | None = None
    manuscript: str | None = None
    outline: str | None = None
    segments: list[Segment] | None = None
    characters: list[Profile] | None = None
    backgrounds: list[Profile] | None = None
    bible: Memory | None = None
    state: Memory | None = None
    audio_plan: str | None = None
    storyboard: list[Shot] | None = None
