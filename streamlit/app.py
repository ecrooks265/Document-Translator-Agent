import streamlit as st
import requests
import uuid
import hashlib
import PyPDF2
import io
import os

API_BASE = os.getenv("BACKEND_URL", "http://localhost:8000")

st.set_page_config(page_title="Document Translator Service", layout="wide")

MODES = ["Ask about papers", "Translate a document"]

# Initialize Session
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "sent_files" not in st.session_state:
    # Fingerprints of uploads already sent to the backend in this thread,
    # so each PDF is parsed and indexed once instead of on every message.
    st.session_state.sent_files = set()

def file_fingerprint(f, domain: str) -> str:
    # Each research domain has its own Milvus collection, so include it.
    return f"{domain}:{f.name}:{hashlib.sha256(f.getvalue()).hexdigest()}"

def parse_pdfs(uploaded_files):
    parsed_docs = []
    for f in uploaded_files:
        try:
            pdf_reader = PyPDF2.PdfReader(io.BytesIO(f.getvalue()))
            # extract_text() returns None/"" for image-only (scanned) pages
            text = "\n".join((page.extract_text() or "") for page in pdf_reader.pages)
            if not text.strip():
                st.warning(f"{f.name} has no extractable text (scanned PDF?). Skipping.")
                continue
            parsed_docs.append({
                "filename": f.name,
                "content": text
            })
        except Exception as e:
            st.error(f"Could not read {f.name}: {e}")
    return parsed_docs

def qa_page():
    """Chat with the LangGraph RAG backend about uploaded research papers."""
    with st.sidebar:
        st.header("Upload & Settings")
        research_domain = st.selectbox(
            "Research Domain",
            ["AI", "Security", "Other"],
            help="Filters the context for the RAG system."
        )
    
        uploaded_files = st.file_uploader(
            "Upload Papers (PDF)",
            type=["pdf"],
            accept_multiple_files=True
        )
    
        if st.button("Clear Conversation"):
            st.session_state.chat_history = []
            st.session_state.thread_id = str(uuid.uuid4())
            # sent_files is kept: Milvus collections outlive a conversation, so
            # re-sending the same papers would only add duplicate vectors.
            st.rerun()

    st.title("Academic Document Assistant")
    st.caption("Ask in any language: answers come back in the language you write in.")

    # Display Chat History
    for message in st.session_state.chat_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    if prompt := st.chat_input("Ask a question about your uploaded papers..."):

        # 2. Immediate UI Update
        st.session_state.chat_history.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        # 3. Processing & API Request
        with st.chat_message("assistant"):
            with st.spinner("Parsing, Indexing, and Translating..."):
                try:
                    # Parse PDFs on-the-fly
                    new_files = [
                        f for f in (uploaded_files or [])
                        if file_fingerprint(f, research_domain) not in st.session_state.sent_files
                    ]
                    docs_context = parse_pdfs(new_files)
                
                    # Construct the monolithic payload
                    payload = {
                        "input": {
                            "messages": [{"role": "user", "content": prompt}],
                            "context_docs": docs_context,
                            "domain": research_domain,
                        },
                        "config": {
                            "configurable": {"thread_id": st.session_state.thread_id}
                        }
                    }

                    response = requests.post(f"{API_BASE}/invoke", json=payload, timeout=180)
                    response.raise_for_status()

                    data = response.json()
                    st.session_state.sent_files.update(file_fingerprint(f, research_domain) for f in new_files)

                    # Logic to handle both dictionary and raw string responses
                    if isinstance(data, dict):
                        clean_response = data.get("output", {}).get("messages", str(data))
                    else:
                        clean_response = data

                    # Now display and save
                    st.markdown(clean_response)
                    st.session_state.chat_history.append({"role": "assistant", "content": clean_response})
                except Exception as e:
                    st.error(f"System Error: {str(e)}")


with st.sidebar:
    mode = st.radio("Mode", MODES, horizontal=True, label_visibility="collapsed")

if mode == MODES[0]:
    qa_page()
else:
    from translate_page import translate_page
    translate_page()
