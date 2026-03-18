import streamlit as st
import requests
import uuid
import PyPDF2
import io
import os

API_BASE = os.getenv("BACKEND_URL")

st.set_page_config(page_title="Document Translator Service", layout="wide")

# Initialize Session
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

def parse_pdfs(uploaded_files):
    parsed_docs = []
    for f in uploaded_files:
        try:
            pdf_reader = PyPDF2.PdfReader(io.BytesIO(f.read()))
            text = ""
            for page in pdf_reader.pages:
                text += page.extract_text() + "\n"
            parsed_docs.append({
                "filename": f.name,
                "content": text
            })
        except Exception as e:
            st.error(f"Could not read {f.name}: {e}")
    return parsed_docs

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
        st.rerun()

st.title("Academic Document Assistant")
st.caption("Supports English, Spanish, French, and Italian")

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
                docs_context = parse_pdfs(uploaded_files)
                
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