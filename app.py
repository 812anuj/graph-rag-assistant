
import streamlit as st
from pathlib import Path

from src.config.settings import Settings
from src.graph.neo4j_connection import Neo4jConnection
from src.retrieval.graph_rag_retriever import GraphRAGRetriever
from src.ingestion.document_ingestion_service import DocumentIngestionService
from src.graph.graph_builder import GraphBuilder

st.set_page_config(
    page_title="Graph RAG Assistant",
    page_icon="🧠",
    layout="wide",
)

st.title("🧠 Graph RAG Assistant")
st.markdown("Upload PDFs and ask questions about your selected document.")

settings = Settings()
UPLOAD_DIR = Path("data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@st.cache_resource
def initialize_backend(_settings):
    connection = Neo4jConnection(_settings)
    connection.verify_connection()

    retriever = GraphRAGRetriever(connection, _settings)
    ingestion_service = DocumentIngestionService(_settings, connection)
    graph_builder = GraphBuilder(connection)

    return connection, retriever, ingestion_service, graph_builder


try:
    connection, retriever, ingestion_service, graph_builder = (
        initialize_backend(settings)
    )
    st.success("Connected to Neo4j successfully!")
except Exception as e:
    st.error(f"Backend connection failed: {e}")
    st.stop()


# PDF upload
st.sidebar.header("📄 Document Management")

uploaded_files = st.sidebar.file_uploader(
    "Upload PDF files",
    type=["pdf"],
    accept_multiple_files=True,
)

if uploaded_files:
    for uploaded_file in uploaded_files:
        save_path = UPLOAD_DIR / uploaded_file.name
        save_path.write_bytes(uploaded_file.getvalue())

        try:
            with st.sidebar.spinner(f"Processing {uploaded_file.name}..."):
                result = ingestion_service.ingest_pdf(save_path)

            if result["already_exists"]:
                st.sidebar.info(
                    f"{uploaded_file.name} is already indexed."
                )
            else:
                st.sidebar.success(
                    f"Indexed {uploaded_file.name}: "
                    f"{result['total_chunks']} chunks"
                )

        except Exception as e:
            st.sidebar.error(
                f"Failed to process {uploaded_file.name}: {e}"
            )


# Fetch indexed documents
documents_query = """
MATCH (d:Document)
RETURN d.id AS id, d.name AS name
ORDER BY d.name
"""

with connection.driver.session(database=connection.database) as session:
    records = session.run(documents_query)
    documents = [record.data() for record in records]

if not documents:
    st.info("Upload a PDF to begin.")
    st.stop()


document_options = {
    f"{doc['name']} ({doc['id'][:8]})": doc["id"]
    for doc in documents
}

selected_label = st.sidebar.selectbox(
    "Select a document",
    options=list(document_options.keys()),
)

selected_document_id = document_options[selected_label]


# Chat history per selected document
if "messages" not in st.session_state:
    st.session_state.messages = {}

if selected_document_id not in st.session_state.messages:
    st.session_state.messages[selected_document_id] = []

messages = st.session_state.messages[selected_document_id]

for message in messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])


question = st.chat_input("Ask your question about this document...")

if question:
    messages.append({"role": "user", "content": question})

    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Searching selected document..."):
            try:
                results = retriever.retrieve(
                    question=question,
                    top_k=5,
                    max_hops=2,
                    document_id=selected_document_id,
                )

                st.caption(
                    f"Detected entity: {results['entity_name']}"
                )

                answer = results["answer"]
                sources = results["sources"]

                st.markdown(answer)

                with st.expander("📚 View Retrieved Source Passages"):
                    if sources:
                        for source in sources:
                            st.markdown(
                                f"**Chunk ID:** `{source['chunk_id']}`"
                            )
                            st.markdown(
                                f"**PDF Page:** {source['page_number']}"
                            )
                            st.write(
                                "**Similarity Score:**",
                                source["score"],
                            )
                            st.write(
                                "**Retrieved Through:**",
                                source["retrieval_sources"],
                            )
                            st.markdown("**Passage:**")
                            st.write(source["text"])
                            st.divider()
                    else:
                        st.info("No source passages available.")

                messages.append({
                    "role": "assistant",
                    "content": answer,
                })

            except Exception as e:
                st.error(f"Something went wrong: {e}")
