
import hashlib
from pathlib import Path

from src.config.settings import Settings
from src.graph.neo4j_connection import Neo4jConnection
from src.graph.graph_builder import GraphBuilder
from src.ingestion.document_loader import DocumentLoader
from src.ingestion.text_splitter import TextSplitter
from src.ingestion.graph_pipeline import GraphPipeline
from src.retrieval.semantic_search import SemanticSearch


class DocumentIngestionService:

    def __init__(
        self,
        settings: Settings,
        connection: Neo4jConnection
    ):
        self.settings = settings
        self.connection = connection

        self.document_loader = DocumentLoader()
        self.text_splitter = TextSplitter()

        self.graph_builder = GraphBuilder(connection)
        self.graph_pipeline = GraphPipeline(settings, connection)
        self.semantic_search = SemanticSearch(connection)


    
    def ingest_pdf(self, file_path: str | Path):
        pdf_path = Path(file_path)

        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        file_hash = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        document_id = file_hash

        # Prevent duplicate ingestion
        if self.graph_builder.document_exists(document_id):
            return {
                "already_exists": True,
                "document_id": document_id,
                "document_name": pdf_path.name,
            }

        # Load and split PDF
        documents = self.document_loader.load_pdf(pdf_path)

        if not documents:
            raise ValueError("The PDF contains no readable pages.")

        chunks = self.text_splitter.split_documents(documents)

        if not chunks:
            raise ValueError("No text chunks could be extracted from the PDF.")

        # Save document metadata
        self.graph_builder.save_document({
            "id": document_id,
            "name": pdf_path.name,
            "file_path": str(pdf_path),
            "total_pages": len(documents),
        })

        # Create vector index and store embeddings
        self.semantic_search.create_vector_index()
        self.semantic_search.embed_and_store_chunks(
            chunks=chunks,
            document_id=document_id,
        )

        # Extract entities and relationships
        self.graph_pipeline.process_documents(
            chunks=chunks,
            document_id=document_id,
        )

        return {
            "already_exists": False,
            "document_id": document_id,
            "document_name": pdf_path.name,
            "total_pages": len(documents),
            "total_chunks": len(chunks),
        }
