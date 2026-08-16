import base64
import os
import streamlit as st


def _get_heart_bg_base64() -> str:
    paths = [
        r"C:\Users\pilla\.gemini\antigravity\brain\c01aeb47-1428-4f84-9dd6-7ca5695df087\realistic_heart_bg_1786102885336.jpg",
        os.path.join(os.path.dirname(__file__), "..", "assets", "realistic_heart_bg.jpg"),
    ]
    for p in paths:
        if os.path.exists(p):
            try:
                with open(p, "rb") as f:
                    return base64.b64encode(f.read()).decode("utf-8")
            except Exception:
                pass
    return ""


def apply_theme() -> None:
    """Apply the custom theme, realistic background heart image, and modern UI styles."""
    heart_b64 = _get_heart_bg_base64()
    if heart_b64:
        heart_element = f'<img src="data:image/jpeg;base64,{heart_b64}" class="bg-heart-img" alt="Realistic Heart" />'
    else:
        heart_element = '<div class="bg-heart-symbol">🫀</div>'

    theme_css = f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700;800&family=Inter:wght@300;400;500;600;700&display=swap');

    html, body, [class*="st-"] {{
        font-family: 'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }}

    /* Hide default Streamlit headers & footers */
    header[data-testid="stHeader"] {{
        background: transparent !important;
    }}
    #MainMenu {{visibility: hidden;}}
    footer {{visibility: hidden;}}

    /* Main background */
    .stApp {{
        background: linear-gradient(135deg, #070b14 0%, #0f172a 50%, #1e1b4b 100%) !important;
        background-attachment: fixed !important;
        color: #f8fafc;
    }}

    /* Fixed Static Realistic Background Heart Image */
    .bg-heart-wrapper {{
        position: fixed;
        top: 50%;
        left: 55%;
        transform: translate(-50%, -50%);
        z-index: 0;
        pointer-events: none;
        display: flex;
        align-items: center;
        justify-content: center;
        opacity: 0.30;
    }}
    
    .bg-heart-img {{
        width: 500px;
        height: 500px;
        object-fit: cover;
        border-radius: 50%;
        filter: drop-shadow(0 0 50px rgba(239, 68, 68, 0.6)) contrast(1.15) brightness(0.95);
        user-select: none;
        mask-image: radial-gradient(circle, rgba(0,0,0,1) 45%, rgba(0,0,0,0) 80%);
        -webkit-mask-image: radial-gradient(circle, rgba(0,0,0,1) 45%, rgba(0,0,0,0) 80%);
    }}

    .bg-heart-symbol {{
        font-size: 320px;
        color: #ef4444;
        filter: drop-shadow(0 0 60px rgba(239, 68, 68, 0.8));
        line-height: 1;
        user-select: none;
    }}


    /* Content styling */
    .main .block-container {{
        position: relative;
        z-index: 1;
        padding-top: 2rem;
        padding-bottom: 3rem;
        max-width: 1250px;
    }}

    /* Titles & Headers */
    h1, h2, h3, h4, h5, h6 {{
        color: #f8fafc !important;
        font-weight: 700 !important;
        letter-spacing: -0.02em !important;
    }}
    
    h1 {{
        font-size: 2.25rem !important;
        background: linear-gradient(135deg, #ffffff 0%, #cbd5e1 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }}

    h2 {{
        font-size: 1.75rem !important;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08);
        padding-bottom: 0.5rem;
        margin-bottom: 1.25rem;
    }}

    /* Glassmorphism Containers & Cards */
    [data-testid="stVerticalBlockBorderWrapper"] > div {{
        background: rgba(15, 23, 42, 0.65) !important;
        backdrop-filter: blur(16px) !important;
        -webkit-backdrop-filter: blur(16px) !important;
        border: 1px solid rgba(255, 255, 255, 0.08) !important;
        border-radius: 16px !important;
        box-shadow: 0 10px 30px -5px rgba(0, 0, 0, 0.3) !important;
        transition: transform 0.2s ease, box-shadow 0.2s ease;
    }}

    [data-testid="stVerticalBlockBorderWrapper"] > div:hover {{
        border-color: rgba(99, 102, 241, 0.3) !important;
        box-shadow: 0 12px 35px -5px rgba(99, 102, 241, 0.15) !important;
    }}

    /* Stat Cards / Metrics */
    [data-testid="stMetric"] {{
        background: rgba(30, 41, 59, 0.5) !important;
        padding: 1.25rem !important;
        border-radius: 14px !important;
        border: 1px solid rgba(255, 255, 255, 0.06) !important;
    }}

    [data-testid="stMetricLabel"] {{
        color: #94a3b8 !important;
        font-size: 0.875rem !important;
        font-weight: 600 !important;
        text-transform: uppercase !important;
        letter-spacing: 0.05em !important;
    }}

    [data-testid="stMetricValue"] {{
        color: #38bdf8 !important;
        font-weight: 700 !important;
        font-size: 1.75rem !important;
    }}

    /* Buttons */
    .stButton > button {{
        background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%) !important;
        color: #ffffff !important;
        font-weight: 600 !important;
        border: none !important;
        border-radius: 10px !important;
        padding: 0.5rem 1.25rem !important;
        box-shadow: 0 4px 14px rgba(37, 99, 235, 0.35) !important;
        transition: all 0.2s ease !important;
    }}

    .stButton > button:hover {{
        background: linear-gradient(135deg, #60a5fa 0%, #3b82f6 100%) !important;
        transform: translateY(-1px) !important;
        box-shadow: 0 6px 20px rgba(37, 99, 235, 0.5) !important;
    }}

    .stButton > button:active {{
        transform: translateY(0) !important;
    }}

    /* Inputs & Selectboxes */
    .stTextInput input, .stSelectbox [data-baseweb="select"], .stTextArea textarea, .stNumberInput input {{
        background: rgba(15, 23, 42, 0.8) !important;
        border: 1px solid rgba(255, 255, 255, 0.12) !important;
        border-radius: 10px !important;
        color: #f8fafc !important;
    }}

    .stTextInput input:focus, .stTextArea textarea:focus {{
        border-color: #38bdf8 !important;
        box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.25) !important;
    }}

    /* Tabs */
    .stTabs [data-baseweb="tab-list"] {{
        background: rgba(15, 23, 42, 0.7) !important;
        border-radius: 12px !important;
        padding: 4px !important;
        border: 1px solid rgba(255, 255, 255, 0.08) !important;
    }}

    .stTabs [data-baseweb="tab"] {{
        color: #94a3b8 !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        padding: 8px 16px !important;
    }}

    .stTabs [aria-selected="true"] {{
        background: rgba(37, 99, 235, 0.8) !important;
        color: #ffffff !important;
    }}

    /* Sidebar Styling */
    section[data-testid="stSidebar"] {{
        background: rgba(15, 23, 42, 0.85) !important;
        backdrop-filter: blur(20px) !important;
        border-right: 1px solid rgba(255, 255, 255, 0.08) !important;
    }}

    /* Status Badges */
    .status-badge {{
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 12px;
        border-radius: 20px;
        font-size: 0.8rem;
        font-weight: 600;
        background: rgba(56, 189, 248, 0.15);
        color: #38bdf8;
        border: 1px solid rgba(56, 189, 248, 0.3);
    }}
    
    /* Clean up dividers */
    hr {{
        border-color: rgba(255, 255, 255, 0.08) !important;
    }}
    </style>

    <!-- Static Realistic Background Heart HTML -->
    <div class="bg-heart-wrapper">
        {heart_element}
    </div>
    """
    st.markdown(theme_css, unsafe_allow_html=True)


