"""Modern, minimal dark UI theme for Optix — designed for clarity and ease of use."""

from __future__ import annotations


def get_custom_css(accent_color: str = "#10a37f") -> str:
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@500;600;700;800&family=Inter:wght@400;500;600;700&display=swap');

:root {{
    --bg-canvas: #0f1115;
    --bg-sidebar: #13161c;
    --bg-surface: #181c24;
    --bg-surface-hover: #1f2430;
    --bg-elevated: #1c212b;
    --bg-input: #171b23;
    --border-subtle: rgba(255, 255, 255, 0.07);
    --border-strong: rgba(255, 255, 255, 0.14);
    --text-primary: #f3f4f6;
    --text-secondary: #9ca3af;
    --text-muted: #6b7280;
    --accent: {accent_color};
    --accent-soft: color-mix(in srgb, {accent_color} 15%, transparent);
    --accent-border: color-mix(in srgb, {accent_color} 42%, transparent);
    --radius-sm: 10px;
    --radius-md: 14px;
    --radius-lg: 20px;
}}

html, body, [class*="css"] {{
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    color: var(--text-primary);
}}

/* Global app canvas */
.stApp {{
    background:
        radial-gradient(900px 420px at 55% -120px, color-mix(in srgb, {accent_color} 12%, transparent), transparent 65%),
        var(--bg-canvas);
}}

header[data-testid="stHeader"] {{
    background-color: rgba(15, 17, 21, 0.78);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--border-subtle);
}}

#MainMenu, footer {{
    visibility: hidden;
}}

/* Spacious, balanced main column */
.block-container {{
    max-width: 900px !important;
    padding-top: 3.1rem !important;
    padding-bottom: 7rem !important;
    padding-left: 1.5rem !important;
    padding-right: 1.5rem !important;
}}

/* Sidebar — calm & minimal */
section[data-testid="stSidebar"] {{
    background-color: var(--bg-sidebar) !important;
    border-right: 1px solid var(--border-subtle) !important;
}}

section[data-testid="stSidebar"] > div:first-child {{
    padding-top: 0.75rem;
}}

section[data-testid="stSidebar"] .stButton > button {{
    border-radius: var(--radius-sm);
    border: 1px solid transparent;
    font-size: 0.85rem;
    font-weight: 500;
    padding: 0.44rem 0.7rem;
    transition: background-color 0.16s ease, border-color 0.16s ease, transform 0.1s ease;
    text-align: left;
    justify-content: flex-start;
}}

section[data-testid="stSidebar"] .stButton > button[kind="secondary"] {{
    background: transparent;
    color: var(--text-secondary);
}}

section[data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover {{
    background: rgba(255, 255, 255, 0.06);
    color: var(--text-primary);
    border-color: var(--border-subtle);
}}

section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
    background: var(--accent-soft);
    border: 1px solid var(--accent-border);
    color: var(--text-primary);
    font-weight: 600;
    justify-content: center;
}}

section[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {{
    background: color-mix(in srgb, {accent_color} 24%, transparent);
}}

/* Clean brand lockup */
.ox-brand {{
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 4px 2px 14px 2px;
}}

.ox-brand-mark {{
    width: 32px;
    height: 32px;
    border-radius: 9px;
    background: linear-gradient(135deg, {accent_color}, color-mix(in srgb, {accent_color} 55%, #38bdf8));
    display: flex;
    align-items: center;
    justify-content: center;
    font-family: 'Plus Jakarta Sans', sans-serif;
    font-weight: 800;
    font-size: 0.98rem;
    color: #fff;
    box-shadow: 0 6px 18px color-mix(in srgb, {accent_color} 32%, transparent);
    flex-shrink: 0;
}}

.ox-brand-name {{
    font-family: 'Plus Jakarta Sans', sans-serif;
    font-size: 1.05rem;
    font-weight: 700;
    letter-spacing: -0.025em;
    color: var(--text-primary);
    line-height: 1.1;
}}

.ox-brand-tag {{
    font-size: 0.7rem;
    color: var(--text-muted);
    margin-top: 1px;
}}

.ox-label {{
    font-size: 0.67rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-muted);
    margin: 14px 2px 6px 2px;
}}

/* Compact single-line header */
.ox-topbar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 6px 0 12px 0;
    margin-bottom: 6px;
    border-bottom: 1px solid var(--border-subtle);
}}

.ox-topbar-left {{
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
}}

.ox-topbar-title {{
    font-family: 'Plus Jakarta Sans', sans-serif;
    font-size: 0.98rem;
    font-weight: 600;
    color: var(--text-primary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}

.ox-topbar-ws {{
    font-size: 0.78rem;
    color: var(--text-muted);
    font-weight: 500;
}}

/* Subtle pills */
.ox-pill-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
}}

.ox-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 500;
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    color: var(--text-secondary);
    white-space: nowrap;
    max-width: 280px;
    overflow: hidden;
    text-overflow: ellipsis;
}}

.ox-pill-accent {{
    background: var(--accent-soft);
    border-color: var(--accent-border);
    color: var(--text-primary);
}}

.ox-pill-warn {{
    background: rgba(245, 158, 11, 0.12);
    border-color: rgba(245, 158, 11, 0.35);
    color: #fde68a;
}}

.ox-pill-err {{
    background: rgba(239, 68, 68, 0.12);
    border-color: rgba(239, 68, 68, 0.35);
    color: #fecaca;
}}

.ox-dot {{
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--accent);
    flex-shrink: 0;
}}

.ox-dot-warn {{
    background: #f59e0b;
}}

.ox-dot-err {{
    background: #ef4444;
}}

/* Redesigned Front Page Hero */
.ox-hero {{
    text-align: center;
    padding: 2.4rem 1rem 1.4rem 1rem;
    max-width: 640px;
    margin: 0 auto;
}}

.ox-hero-badge {{
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 5px 12px;
    border-radius: 999px;
    background: var(--accent-soft);
    border: 1px solid var(--accent-border);
    font-size: 0.74rem;
    font-weight: 600;
    color: var(--text-primary);
    margin-bottom: 1.1rem;
}}

.ox-hero-title {{
    font-family: 'Plus Jakarta Sans', sans-serif;
    font-size: 2.35rem;
    font-weight: 800;
    letter-spacing: -0.04em;
    line-height: 1.12;
    margin: 0 0 0.75rem 0;
    background: linear-gradient(135deg, #ffffff 30%, color-mix(in srgb, {accent_color} 78%, #67e8f9) 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}}

.ox-hero-sub {{
    font-size: 0.98rem;
    color: var(--text-secondary);
    line-height: 1.55;
    margin: 0 auto;
}}

.ox-section-hint {{
    font-size: 0.74rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--text-muted);
    margin: 1.1rem 0 0.55rem 0;
}}

/* Clean file chip strip on chat front page */
.ox-context-strip {{
    display: flex;
    flex-wrap: wrap;
    gap: 7px;
    justify-content: center;
    margin: 0.95rem auto 0.25rem auto;
}}

.ox-file-chip {{
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 6px 12px;
    border-radius: 12px;
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    font-size: 0.78rem;
    color: var(--text-primary);
    max-width: 310px;
}}

.ox-file-chip-name {{
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    font-weight: 500;
}}

.ox-file-chip-size {{
    color: var(--text-muted);
    font-size: 0.72rem;
    flex-shrink: 0;
}}

/* Main stage action / starter cards */
.stMain .stButton > button {{
    border-radius: 12px;
    font-weight: 500;
    transition: background-color 0.16s ease, border-color 0.16s ease, transform 0.12s ease;
}}

.stMain .stButton > button[kind="secondary"] {{
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    color: var(--text-primary);
}}

.stMain .stButton > button[kind="secondary"]:hover {{
    background: var(--bg-surface-hover);
    border-color: var(--accent-border);
    transform: translateY(-1px);
}}

.stMain .stButton > button[kind="primary"] {{
    background: var(--accent);
    border: 1px solid color-mix(in srgb, {accent_color} 75%, #fff);
    color: #fff;
    font-weight: 600;
}}

.stMain .stButton > button[kind="primary"]:hover {{
    background: color-mix(in srgb, {accent_color} 86%, #fff);
}}

/* Starter card wrapper */
.ox-starter-grid-note {{
    font-size: 0.78rem;
    color: var(--text-muted);
    text-align: center;
    margin-top: 0.4rem;
}}

/* Sleek segmented nav */
div[data-testid="stSegmentedControl"] {{
    margin-bottom: 0.25rem;
}}

/* Chat message styling — calm & airy */
[data-testid="stChatMessage"] {{
    padding: 0.9rem 1.05rem !important;
    border-radius: var(--radius-md) !important;
    margin-bottom: 0.55rem !important;
    background: transparent;
}}

[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {{
    background: var(--bg-elevated) !important;
    border: 1px solid var(--border-subtle) !important;
}}

[data-testid="stChatMessage"] p {{
    line-height: 1.65;
    font-size: 0.95rem;
}}

[data-testid="stChatMessageAvatarUser"],
[data-testid="stChatMessageAvatarAssistant"] {{
    border-radius: 10px !important;
    border: 1px solid var(--border-subtle) !important;
    background: var(--bg-surface) !important;
    color: var(--text-primary) !important;
}}

/* Bottom composer */
[data-testid="stChatInput"] {{
    background-color: var(--bg-input) !important;
    border: 1px solid var(--border-strong) !important;
    border-radius: var(--radius-lg) !important;
    box-shadow: 0 10px 36px rgba(0, 0, 0, 0.42) !important;
    transition: border-color 0.16s ease, box-shadow 0.16s ease;
}}

[data-testid="stChatInput"]:focus-within {{
    border-color: var(--accent-border) !important;
    box-shadow: 0 0 0 2px var(--accent-soft), 0 14px 40px rgba(0, 0, 0, 0.5) !important;
}}

/* Cards (Library, Plugins, Settings) */
.vm-card {{
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-md);
    padding: 15px 16px;
    margin-bottom: 10px;
    transition: border-color 0.15s ease, background-color 0.15s ease;
}}

.vm-card-active {{
    border-color: var(--accent-border);
    background: linear-gradient(180deg, color-mix(in srgb, {accent_color} 8%, var(--bg-surface)), var(--bg-surface));
}}

.vm-card-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 6px;
}}

.vm-card-title {{
    font-family: 'Plus Jakarta Sans', sans-serif;
    font-size: 0.96rem;
    font-weight: 600;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 8px;
}}

.vm-card-desc {{
    font-size: 0.84rem;
    color: var(--text-secondary);
    line-height: 1.48;
    margin-bottom: 6px;
}}

.vm-pill {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 9px;
    border-radius: 999px;
    font-size: 0.72rem;
    font-weight: 500;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid var(--border-subtle);
    color: var(--text-secondary);
    white-space: nowrap;
}}

.vm-pill-accent {{
    background: var(--accent-soft);
    border-color: var(--accent-border);
    color: var(--text-primary);
}}

.vm-status-dot {{
    display: inline-block;
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--accent);
    box-shadow: 0 0 8px var(--accent);
}}

.vm-tag-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    margin-top: 4px;
}}

.vm-tag {{
    font-size: 0.7rem;
    padding: 2px 8px;
    border-radius: 6px;
    background: rgba(255, 255, 255, 0.04);
    color: var(--text-muted);
    border: 1px solid var(--border-subtle);
}}

.vm-pill-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
}}

/* Stat tiles */
.vm-stat-grid {{
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
    margin: 6px 0 16px 0;
}}

.vm-stat {{
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: 12px;
    padding: 12px 14px;
}}

.vm-stat-val {{
    font-family: 'Plus Jakarta Sans', sans-serif;
    font-size: 1.25rem;
    font-weight: 700;
    color: var(--text-primary);
}}

.vm-stat-lbl {{
    font-size: 0.73rem;
    color: var(--text-muted);
    margin-top: 1px;
}}

/* Web source chips */
.vm-sources {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 8px;
}}

.vm-source-chip {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 0.74rem;
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    color: var(--text-secondary) !important;
    text-decoration: none !important;
    max-width: 260px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    transition: all 0.15s ease;
}}

.vm-source-chip:hover {{
    border-color: var(--accent-border);
    color: var(--text-primary) !important;
    background: var(--accent-soft);
}}

/* Friendly sleek progress loader */
@keyframes ox-indeterminate {{
    0% {{ transform: translateX(-100%); width: 38%; }}
    50% {{ transform: translateX(70%); width: 48%; }}
    100% {{ transform: translateX(220%); width: 38%; }}
}}

@keyframes ox-pulse {{
    0%, 100% {{ opacity: 0.4; }}
    50% {{ opacity: 1; }}
}}

.vm-loader-card {{
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: 12px;
    padding: 12px 15px;
    margin: 6px 0 10px 0;
}}

.vm-loader-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 8px;
}}

.vm-loader-stage {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--text-primary);
}}

.vm-loader-indicator {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--accent);
    animation: ox-pulse 1.1s ease-in-out infinite;
}}

.vm-loader-detail {{
    font-size: 0.76rem;
    color: var(--text-secondary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}

.vm-loader-track {{
    width: 100%;
    height: 4px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.08);
    overflow: hidden;
}}

.vm-loader-bar {{
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, transparent, var(--accent), #67e8f9, var(--accent), transparent);
    animation: ox-indeterminate 1.2s ease-in-out infinite;
}}

.vm-loader-bar-fixed {{
    height: 100%;
    border-radius: 999px;
    background: var(--accent);
    transition: width 0.25s ease;
}}

.vm-step-row {{
    display: flex;
    gap: 12px;
    margin-top: 9px;
    font-size: 0.7rem;
    color: var(--text-muted);
}}

.vm-step-active {{
    color: var(--text-primary);
    font-weight: 600;
}}

.vm-step-done {{
    color: var(--accent);
}}

/* Friendly notice & error bars */
.vm-notice-bar {{
    display: flex;
    align-items: center;
    gap: 9px;
    padding: 9px 13px;
    border-radius: 10px;
    font-size: 0.82rem;
    margin-bottom: 8px;
    background: var(--accent-soft);
    border: 1px solid var(--accent-border);
    color: var(--text-primary);
}}

.vm-error-card {{
    background: rgba(239, 68, 68, 0.1);
    border: 1px solid rgba(239, 68, 68, 0.35);
    border-radius: 10px;
    padding: 10px 14px;
    font-size: 0.85rem;
    color: #fecaca;
    margin-bottom: 8px;
}}

/* Clean expanders & upload dropzone */
div[data-testid="stExpander"] {{
    border-radius: 12px !important;
    border-color: var(--border-subtle) !important;
    background: var(--bg-surface);
}}

[data-testid="stFileUploaderDropzone"] {{
    border-radius: 14px !important;
    border: 1px dashed var(--border-strong) !important;
    background: var(--bg-surface) !important;
    padding: 1.1rem !important;
}}

[data-testid="stFileUploaderDropzone"]:hover {{
    border-color: var(--accent-border) !important;
    background: color-mix(in srgb, {accent_color} 6%, var(--bg-surface)) !important;
}}

/* Scrollbar polish */
::-webkit-scrollbar {{
    width: 6px;
    height: 6px;
}}
::-webkit-scrollbar-thumb {{
    background: rgba(255, 255, 255, 0.12);
    border-radius: 999px;
}}
::-webkit-scrollbar-thumb:hover {{
    background: rgba(255, 255, 255, 0.22);
}}

/* Responsive tweak for small screens */
@media (max-width: 640px) {{
    .ox-hero-title {{
        font-size: 1.75rem;
    }}
    .vm-stat-grid {{
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }}
}}
</style>
"""
