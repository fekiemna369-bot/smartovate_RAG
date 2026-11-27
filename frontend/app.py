"""US 4.1 — Streamlit chatbot for Smartovate consultants.

- connected to the FastAPI backend (API_URL)
- conversation history kept in the Streamlit session
- each answer shows links to the source documents it cites
"""

import os

import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
REQUEST_TIMEOUT_S = 90

st.set_page_config(page_title="Smartovate Knowledge Assistant", page_icon="💬")


def check_api() -> bool:
    try:
        return requests.get(f"{API_URL}/api/health", timeout=5).ok
    except requests.RequestException:
        return False


def ask(question: str, history: list[dict], top_k: int) -> dict:
    """Call the backend; errors are returned as an assistant message."""
    payload = {
        "question": question,
        "history": [{"role": m["role"], "content": m["content"]} for m in history],
        "top_k": top_k,
    }
    try:
        response = requests.post(
            f"{API_URL}/api/chat", json=payload, timeout=REQUEST_TIMEOUT_S
        )
    except requests.Timeout:
        return {"content": "⏱️ Le serveur a mis trop de temps à répondre.", "sources": []}
    except requests.RequestException:
        return {"content": "❌ Impossible de joindre l'API.", "sources": []}

    if response.status_code != 200:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        return {"content": f"⚠️ Erreur {response.status_code} : {detail}", "sources": []}

    data = response.json()
    return {
        "content": data["answer"],
        "sources": data["sources"],
        "latency_ms": data.get("latency_ms"),
    }


def render_sources(message: dict) -> None:
    sources = message.get("sources") or []
    cited = [s for s in sources if s["cited"]]
    if not sources:
        return
    shown = cited or sources
    label = "Sources citées" if cited else "Documents consultés"
    with st.expander(f"📄 {label} ({len(shown)})"):
        for source in shown:
            st.markdown(
                f"**[{source['id']}] [{source['filename']}]({source['url']})** "
                f"— score {source['score']:.2f}"
            )
            st.caption(source["snippet"] + "…")
    if message.get("latency_ms") is not None:
        st.caption(f"Réponse en {message['latency_ms'] / 1000:.1f} s")


# --- sidebar ------------------------------------------------------------------
with st.sidebar:
    st.title("💬 Smartovate KB")
    st.caption("Assistant de connaissances interne — Amazon Bedrock + OpenSearch")
    if check_api():
        st.success("API connectée")
    else:
        st.error(f"API injoignable ({API_URL})")
    top_k = st.slider("Nombre d'extraits (Top-K)", 1, 10, 5)
    if st.button("🗑️ Nouvelle conversation", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

# --- conversation ---------------------------------------------------------------
if "messages" not in st.session_state:
    st.session_state.messages = []

st.header("Posez vos questions à la base documentaire")

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            render_sources(message)

if question := st.chat_input("Ex : Quelle est la procédure de gestion d'un incident P1 ?"):
    history = list(st.session_state.messages)
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Recherche dans les documents…"):
            reply = ask(question, history, top_k)
        st.markdown(reply["content"])
        render_sources(reply)

    st.session_state.messages.append({"role": "assistant", **reply})
