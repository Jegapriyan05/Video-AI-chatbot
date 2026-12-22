"""Modular plugin registry for Optix.

Each plugin directly enhances system instructions, attaches native Gemini tools
(Google Search, Code Execution, URL Context, Thinking), or exposes quick prompts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PluginSpec:
    id: str
    name: str
    icon: str
    category: str
    tagline: str
    description: str
    kind: str  # "Prompt Engine" | "Gemini Tool" | "Reasoning"
    uses_gemini_tool: bool = False
    capabilities: list[str] = field(default_factory=list)
    instruction: str = ""
    quick_prompts: list[dict[str, str]] = field(default_factory=list)


PLUGINS: list[PluginSpec] = [
    PluginSpec(
        id="deep_insight",
        name="Story Moral & Deep Insight",
        icon="🧠",
        category="Video Core",
        tagline="Uncover themes, symbolism, emotional arcs, and core morals.",
        description=(
            "Enhances the original core strength of this project: tracks narrative progression, "
            "character motives, visual metaphors, subtext, and delivers a clear conclusion or moral."
        ),
        kind="Prompt Engine",
        capabilities=["Story arc", "Symbolism", "Core moral", "Tone analysis"],
        instruction=(
            "PLUGIN [Story Moral & Deep Insight]: Trace the narrative arc, key turning points, "
            "visual/auditory symbolism, character intentions, and emotional shifts. Always tie "
            "observations back to the deeper meaning, takeaway, or moral clearly."
        ),
        quick_prompts=[
            {
                "icon": "💡",
                "label": "Moral & Deeper Meaning",
                "prompt": "Explain what happens in this content, the key turning points, visual symbolism, and the deeper meaning or moral of the story.",
            },
            {
                "icon": "🎭",
                "label": "Character & Emotion Arc",
                "prompt": "Break down the emotional arc, motives, and subtle visual cues of each main subject or speaker.",
            },
        ],
    ),
    PluginSpec(
        id="timestamp_scenes",
        name="Timestamp Chapters & Scenes",
        icon="⏱️",
        category="Video Core",
        tagline="Pinpoint every scene transition, event, and key moment in MM:SS.",
        description=(
            "Guides Gemini to anchor visual events, camera cuts, spoken quotes, and chapter "
            "summaries with exact MM:SS timestamps for fast navigation."
        ),
        kind="Prompt Engine",
        capabilities=["MM:SS chapters", "Scene log", "Visual cues", "Key moments"],
        instruction=(
            "PLUGIN [Timestamp Chapters & Scenes]: Whenever referencing events in video or audio, "
            "cite exact approximate timestamps in `[MM:SS]` format. When summarizing, prefer a "
            "clean chronological chapter table or bullet timeline."
        ),
        quick_prompts=[
            {
                "icon": "🗂️",
                "label": "Chapter Timeline",
                "prompt": "Create a clean timestamped chapter outline (`[MM:SS]`) covering every scene change, visual event, and main takeaway.",
            },
            {
                "icon": "🔎",
                "label": "Highlight Key Moments",
                "prompt": "List the top 5 most important moments with `[MM:SS]` timestamps and explain why each moment matters.",
            },
        ],
    ),
    PluginSpec(
        id="transcript_sync",
        name="Transcript & Subtitle Sync",
        icon="📝",
        category="Video Core",
        tagline="Speaker-labeled transcripts and cue-aware SRT/VTT analysis.",
        description=(
            "Formats spoken content with speaker labels and timestamps. Automatically parses "
            "attached `.srt` and `.vtt` subtitle files into structured cues for pinpoint Q&A."
        ),
        kind="Prompt Engine",
        capabilities=["Speaker labels", "SRT/VTT parser", "Quote finder", "Action items"],
        instruction=(
            "PLUGIN [Transcript & Subtitle Sync]: When analyzing audio, video, or attached "
            "SRT/VTT subtitles, preserve speaker labels, exact quotes, and timestamp cues. "
            "Distinguish clearly between what is spoken verbatim and your interpretation."
        ),
        quick_prompts=[
            {
                "icon": "🗣️",
                "label": "Full Transcript",
                "prompt": "Generate a clean, speaker-labeled transcript with `[MM:SS]` timestamps and summarize the key quotes at the end.",
            },
            {
                "icon": "✅",
                "label": "Decisions & Action Items",
                "prompt": "Extract all key decisions, commitments, questions, and action items mentioned with who said what.",
            },
        ],
    ),
    PluginSpec(
        id="multi_compare",
        name="Multi-Content Compare",
        icon="🔀",
        category="Multi-Content",
        tagline="Cross-reference & synthesize across multiple videos, PDFs, or images.",
        description=(
            "Ideal for workspaces with 2+ attached files: compares scenes, arguments, slides, "
            "visual differences, and continuity across every active content item."
        ),
        kind="Prompt Engine",
        capabilities=["Side-by-side matrix", "Cross-file links", "Contradictions", "Synthesis"],
        instruction=(
            "PLUGIN [Multi-Content Compare]: When multiple content items are attached in the "
            "workspace, explicitly reference each item by its exact filename. Highlight agreements, "
            "differences, continuity, and synthesize insights across all active items."
        ),
        quick_prompts=[
            {
                "icon": "⚖️",
                "label": "Compare All Content",
                "prompt": "Compare all active content items side by side in a table covering core message, evidence, differences, and combined insights.",
            },
        ],
    ),
    PluginSpec(
        id="google_search",
        name="Google Search Grounding",
        icon="🌐",
        category="AI Tools",
        tagline="Fact-check claims and research references with live web citations.",
        description=(
            "Attaches Gemini's native Google Search tool so answers can verify facts, brands, "
            "people, or events seen in a video and display clickable source links."
        ),
        kind="Gemini Tool",
        uses_gemini_tool=True,
        capabilities=["Live web search", "Fact-checking", "Source links", "Up-to-date info"],
        instruction=(
            "PLUGIN [Google Search Grounding]: Use Google Search whenever verifying factual claims, "
            "names, dates, products, or external context referenced in the content or user question."
        ),
        quick_prompts=[
            {
                "icon": "🕵️",
                "label": "Fact-Check Claims",
                "prompt": "Identify the main factual claims made in this content and verify them using web search, noting any nuances or corrections.",
            },
        ],
    ),
    PluginSpec(
        id="url_context",
        name="Web URL Context",
        icon="🔗",
        category="AI Tools",
        tagline="Read pasted article/docs URLs alongside your video or files.",
        description=(
            "Attaches Gemini's native URL Context tool so you can drop links into your prompt "
            "to cross-check a video against a blog post, documentation page, or announcement."
        ),
        kind="Gemini Tool",
        uses_gemini_tool=True,
        capabilities=["URL ingestion", "Cross-check docs", "Link + video Q&A"],
        instruction=(
            "PLUGIN [Web URL Context]: When the user includes URLs in their message, inspect "
            "them carefully and integrate their content with any attached workspace files."
        ),
        quick_prompts=[],
    ),
    PluginSpec(
        id="code_execution",
        name="Code & Data Analyzer",
        icon="🧮",
        category="AI Tools",
        tagline="Run Python inside Gemini to analyze CSVs, metrics, or transcripts.",
        description=(
            "Attaches Gemini's native Python Code Execution sandbox. Great for word-frequency "
            "analysis, duration breakdowns, pacing calculations, and CSV/JSON statistics."
        ),
        kind="Gemini Tool",
        uses_gemini_tool=True,
        capabilities=["Python sandbox", "CSV/JSON stats", "Verified math", "Inline output"],
        instruction=(
            "PLUGIN [Code & Data Analyzer]: Use code execution whenever exact arithmetic, "
            "statistical summaries, CSV/JSON parsing, or programmatic verification helps."
        ),
        quick_prompts=[
            {
                "icon": "📊",
                "label": "Analyze Attached Data",
                "prompt": "Inspect the structured data or transcript metrics from the active content using Python and summarize the key statistics.",
            },
        ],
    ),
    PluginSpec(
        id="creator_pack",
        name="Creator Studio Pack",
        icon="🎯",
        category="Creator & Study",
        tagline="YouTube titles, viral hooks, Shorts clips, and SEO captions.",
        description=(
            "Turns long videos into high-retention creator assets: clickable titles, opening "
            "hooks, vertical clip timestamps, thumbnail ideas, hashtags, and descriptions."
        ),
        kind="Prompt Engine",
        capabilities=["Viral hooks", "Shorts clips", "SEO titles", "Thumbnail ideas"],
        instruction=(
            "PLUGIN [Creator Studio Pack]: Think like a top YouTube/Shorts producer. Output "
            "attention-grabbing hooks, concrete edit/clip timestamps, thumbnail concepts, and "
            "concise SEO descriptions tailored to audience retention."
        ),
        quick_prompts=[
            {
                "icon": "🚀",
                "label": "Viral Hooks & Titles",
                "prompt": "Create 5 clickable YouTube titles, 3 opening 5-second hooks, 3 Short/Reel clip ideas with `[MM:SS]` ranges, and a crisp SEO description with hashtags.",
            },
            {
                "icon": "🖼️",
                "label": "Thumbnail Concepts",
                "prompt": "Suggest 3 high-CTR thumbnail concepts based on the strongest visual moments in the video, including overlay text (max 4 words).",
            },
        ],
    ),
    PluginSpec(
        id="study_quiz",
        name="Study Notes & Quiz Maker",
        icon="📚",
        category="Creator & Study",
        tagline="Structured revision notes, flashcards, glossary, and MCQs.",
        description=(
            "Converts lectures, tutorials, PDFs, and notes into active-recall study packs "
            "complete with spaced-repetition Q&A flashcards and graded quiz answers."
        ),
        kind="Prompt Engine",
        capabilities=["Executive notes", "Flashcards", "MCQ quiz", "Key glossary"],
        instruction=(
            "PLUGIN [Study Notes & Quiz Maker]: Organize educational answers with clear headings, "
            "concise definitions, memory anchors, and active-recall practice questions with "
            "answers cleanly separated at the end."
        ),
        quick_prompts=[
            {
                "icon": "📝",
                "label": "Study Guide + Quiz",
                "prompt": "Build a structured study guide with core concepts, a glossary of key terms, 5 flashcards, and a 5-question multiple-choice quiz with an answer key.",
            },
        ],
    ),
    PluginSpec(
        id="deep_reasoning",
        name="Deep Reasoning (Thoughts)",
        icon="🔮",
        category="AI Tools",
        tagline="Shows Gemini's step-by-step thinking trace in a collapsible drawer.",
        description=(
            "Activates Gemini's thinking summary (`include_thoughts=True`) for complex "
            "multi-video deductions, timeline puzzles, and nuanced analysis."
        ),
        kind="Reasoning",
        capabilities=["Thought trace", "Multi-step logic", "Complex Q&A"],
        instruction="",
        quick_prompts=[],
    ),
]

PLUGIN_MAP: dict[str, PluginSpec] = {p.id: p for p in PLUGINS}
PLUGIN_CATEGORIES: list[str] = ["All", "Video Core", "AI Tools", "Creator & Study", "Multi-Content"]


def get_plugin(plugin_id: str) -> PluginSpec | None:
    return PLUGIN_MAP.get(plugin_id)


def get_enabled_plugin_specs(enabled_ids: list[str]) -> list[PluginSpec]:
    return [PLUGIN_MAP[pid] for pid in enabled_ids if pid in PLUGIN_MAP]


def build_combined_system_instruction(
    base_instruction: str,
    response_style: str,
    enabled_ids: list[str],
    active_content_count: int = 0,
) -> str:
    style_notes = {
        "Balanced": "Maintain a clear, helpful, well-structured tone.",
        "Concise": "Keep answers crisp, executive-ready, and focused on high-signal bullets.",
        "Structured": "Use clean Markdown sections, numbered steps, and comparison tables where helpful.",
        "Creative": "Use vivid, engaging language suited for storytellers and creators.",
        "Technical": "Be rigorous, precise, and methodical; avoid fluff.",
    }
    sections = [base_instruction.strip()]
    if response_style in style_notes:
        sections.append(f"RESPONSE STYLE [{response_style}]: {style_notes[response_style]}")

    for plugin in get_enabled_plugin_specs(enabled_ids):
        if plugin.instruction:
            sections.append(plugin.instruction)

    if active_content_count > 1:
        sections.append(
            f"CONTEXT NOTE: There are {active_content_count} active content items attached to this workspace. "
            "Consider all of them carefully and name them when citing evidence."
        )

    return "\n\n".join(s for s in sections if s)


def get_starter_prompts(enabled_ids: list[str], has_content: bool = True) -> list[dict[str, str]]:
    """Collect up to 4 contextual starter prompts from active plugins (with clean defaults)."""
    prompts: list[dict[str, str]] = []
    seen: set[str] = set()
    for plugin in get_enabled_plugin_specs(enabled_ids):
        for qp in plugin.quick_prompts:
            if qp["label"] not in seen:
                seen.add(qp["label"])
                prompts.append(qp)
            if len(prompts) >= 4:
                return prompts

    fallbacks = [
        {
            "icon": "🎬",
            "label": "Summarize & Moral",
            "prompt": "Summarize what happens in the video and explain the deeper meaning or moral clearly.",
        },
        {
            "icon": "⏱️",
            "label": "Timestamp Breakdown",
            "prompt": "Give me a chronological breakdown of key scenes and moments with approximate timestamps.",
        },
        {
            "icon": "📋",
            "label": "Key Takeaways",
            "prompt": "List the top takeaways, notable quotes, and actionable insights from this content.",
        },
        {
            "icon": "💡",
            "label": "Ask Something Creative",
            "prompt": "Give me fresh ideas, alternative perspectives, and follow-up questions inspired by this topic.",
        },
    ]
    if not has_content:
        fallbacks = [
            {
                "icon": "🎬",
                "label": "Plan a Video Analysis",
                "prompt": "What types of videos, transcripts, and documents can I upload to this workspace, and how can we analyze them together?",
            },
            {
                "icon": "✨",
                "label": "Script a Short Video",
                "prompt": "Write a 45-second storytelling video script with a strong hook, rising tension, and memorable moral.",
            },
            {
                "icon": "📚",
                "label": "Build a Study Template",
                "prompt": "Create a clean template for summarizing recorded lectures with timestamps, key terms, and quiz questions.",
            },
            {
                "icon": "🧩",
                "label": "Recommend Plugins",
                "prompt": "Explain how Timestamp Chapters, Transcript Sync, Google Search, and Multi-Content Compare work best together.",
            },
        ]

    for fb in fallbacks:
        if len(prompts) >= 4:
            break
        if fb["label"] not in seen:
            prompts.append(fb)
    return prompts[:4]


def plugin_summary_badge_data(enabled_ids: list[str]) -> list[dict[str, Any]]:
    return [
        {"id": p.id, "label": f"{p.icon} {p.name}", "kind": p.kind}
        for p in get_enabled_plugin_specs(enabled_ids)
    ]
