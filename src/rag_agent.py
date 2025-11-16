import os
from typing import List, Dict, Any, Optional, Literal
from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain.chat_models import init_chat_model
from langgraph.graph import START, StateGraph
from langchain_core.prompts import PromptTemplate
from typing_extensions import TypedDict
from langchain_neo4j import Neo4jGraph
from neo4j_graphrag.llm import OllamaLLM, OpenAILLM
from neo4j import GraphDatabase
from neo4j_graphrag.generation import GraphRAG
from neo4j_graphrag.retrievers import Text2CypherRetriever
import ollama
from moe_chunk import MOEChunker 
from neo4j_graphrag.embeddings import OllamaEmbeddings
from tqdm import tqdm
load_dotenv()


class Neo4jKnowledgeGraphRAG:
    """
    A RAG module for finding similarities in Neo4j knowledge graphs.
    
    Args:
        neo4j_uri: Neo4j database URI (for AuraDB use neo4j+s:// protocol)
        neo4j_username: Neo4j username
        neo4j_password: Neo4j password
        neo4j_database: Neo4j database name (default: "neo4j")
        llm_model: Name of the LLM model to use (default: "gpt-4o")
        llm_provider: Provider of the LLM (default: "openai")
    """
    
    def __init__(
        self,
        neo4j_uri: str,
        neo4j_username: str,
        neo4j_password: str,
        neo4j_database: str = "neo4j",
        llm_model: str = "gpt-oss:latest",
        llm_provider: str = "ollama"
    ):
        self.neo4j_uri = neo4j_uri
        self.neo4j_username = neo4j_username
        self.neo4j_password = neo4j_password
        self.neo4j_database = neo4j_database
        
        # Initialize LLM
        self.llm = init_chat_model(llm_model, model_provider=llm_provider)
        
        # Connect to Neo4j (AuraDB compatible)
        print(f"Connecting to Neo4j at {self.neo4j_uri}...")
        self.graph = Neo4jGraph(
            url=self.neo4j_uri,
            username=self.neo4j_username,
            password=self.neo4j_password,
            database=self.neo4j_database
        )
        self.driver = GraphDatabase.driver(self.neo4j_uri, auth=(self.neo4j_username, self.neo4j_password), database=self.neo4j_database)
        print("Successfully connected to Neo4j!")
        
        # Define the prompt template
        self.prompt_template = """Use the following pieces of context to answer the question at the end.
If you don't know the answer, just say that you don't know, don't try to make up an answer.

Context:
{context}

Question: {question}

Answer:"""
        
        self.prompt = PromptTemplate.from_template(self.prompt_template)
        
        # Define state
        class State(TypedDict):
            question: str
            context: List[Dict]
            answer: str
            
        self.State = State
        
    def _build_similarity_cypher(
        self,
        query: str,
        depth: int = 1,
        relation_type: Literal["in", "out", "both"] = "both",
        entity_label: Optional[str] = None,
        similarity_threshold: Optional[float] = None,
        limit: int = 10
    ) -> str:
        """
        Build a Cypher query for finding similar entities based on relationships.
        
        Args:
            query: The search query or entity identifier
            depth: Depth of relationships to traverse (1-5 recommended)
            relation_type: Direction of relationships - "in", "out", or "both"
            entity_label: Optional label to filter entities (e.g., "Movie", "Person")
            similarity_threshold: Optional threshold for similarity filtering
            limit: Maximum number of results to return
            
        Returns:
            Cypher query string
        """
        depth = max(1, min(depth, 5))  # Limit depth between 1 and 5
        
        # Build relationship pattern based on type
        if relation_type == "in":
            rel_pattern = "<-[r*1..{}]-".format(depth)
        elif relation_type == "out":
            rel_pattern = "-[r*1..{}]->".format(depth)
        else:  # both
            rel_pattern = "-[r*1..{}]-".format(depth)
        
        # Build entity label filter
        label_filter = f":{entity_label}" if entity_label else ""
        
        # Build the Cypher query
        cypher_query = f"""
        // Find the source entity matching the query
        MATCH (source{label_filter})
        
        // Find similar entities through relationship paths
        MATCH (source){rel_pattern}(similar{label_filter})
        WHERE source <> similar
        
        // Calculate similarity based on shared relationships
        WITH similar, 
             count(DISTINCT r) as sharedConnections,
             collect(DISTINCT type(r[0])) as relationshipTypes
        
        // Optional: Apply similarity threshold
        {"WHERE sharedConnections >= " + str(similarity_threshold) if similarity_threshold else ""}
        
        // Return results ordered by similarity
        RETURN labels(similar) AS labels,
            apoc.map.removeKey(properties(similar), "embedding") AS properties
        ORDER BY sharedConnections DESC
        LIMIT {limit}
        """
        
        return cypher_query
    
    def retrieve_similar_entities(
        self,
        query: str,
        depth: int = 1,
        relation_type: Literal["in", "out", "both"] = "both",
        entity_label: Optional[str] = None,
        similarity_threshold: Optional[float] = None,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Retrieve similar entities from the knowledge graph.
        
        Args:
            query: The search query
            depth: Depth of relationships to traverse
            relation_type: Direction of relationships
            entity_label: Optional entity label filter
            similarity_threshold: Optional similarity threshold
            limit: Maximum results
            
        Returns:
            List of similar entities with their properties
        """
        cypher_query = self._build_similarity_cypher(
            query=query,
            depth=depth,
            relation_type=relation_type,
            entity_label=entity_label,
            similarity_threshold=similarity_threshold,
            limit=limit
        )
        
        try:
            result = self.graph.query(cypher_query, params={"query": query})
            return result
        except Exception as e:
            print(f"Error executing Cypher query: {e}")
            return []
    
    def _retrieve(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Retrieve context from knowledge graph."""
        question = state["question"]
        kwargs = state.get("kwargs", {})
        
        context = self.retrieve_similar_entities(
            query=question,
            **kwargs
        )
        
        return {"context": context}
    
    def _generate(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Generate answer based on context."""
        messages = self.prompt.invoke({
            "question": state["question"],
            "context": state["context"]
        })
        response = self.llm.invoke(messages)
        return {"answer": response.content}
    
    def query(
        self,
        question: str,
        depth: int = 1,
        relation_type: Literal["in", "out", "both"] = "both",
        entity_label: Optional[str] = None,
        similarity_threshold: Optional[float] = None,
        limit: int = 10
    ) -> Dict[str, Any]:
        """
        Query the knowledge graph with a question.
        
        Args:
            question: The question to answer
            depth: Depth of relationships to traverse (default: 1)
            relation_type: Direction of relationships - "in", "out", or "both" (default: "both")
            entity_label: Optional entity label filter
            similarity_threshold: Optional similarity threshold
            limit: Maximum results (default: 10)
            
        Returns:
            Dictionary containing answer and context
        """
        # Build workflow
        workflow = StateGraph(self.State).add_sequence([self._retrieve, self._generate])
        workflow.add_edge(START, "_retrieve")
        app = workflow.compile()
        
        # Prepare kwargs for retrieve function
        kwargs = {
            "depth": depth,
            "relation_type": relation_type,
            "entity_label": entity_label,
            "similarity_threshold": similarity_threshold,
            "limit": limit
        }
        
        # Run the application
        response = app.invoke({
            "question": question,
            "kwargs": kwargs
        })
        
        return {
            "answer": response["answer"],
            "context": response["context"],
            "question": question
        }
    
    def test_connection(self) -> bool:
        """
        Test the connection to Neo4j/AuraDB.
        
        Returns:
            True if connection is successful, False otherwise
        """
        try:
            result = self.graph.query("RETURN 1 as test")
            print("✓ Connection test successful!")
            return True
        except Exception as e:
            print(f"✗ Connection test failed: {e}")
            return False
    
    def get_schema(self) -> str:
        """
        Get the database schema.
        
        Returns:
            Schema as a string
        """
        try:
            schema = self.graph.get_schema
            print("Database Schema:")
            print(schema)
            return schema
        except Exception as e:
            print(f"Error getting schema: {e}")
            return ""

    def text_query(self, queries, t2c_llm: Dict):
        """
        Perform semantic similarity search using:
        - t2c_llm to convert the text query into an embedding
        - llm for optional post-processing (not mandatory)
        - Neo4j vector index: entity_embedding_index
        """


        # embedding LLM
        if t2c_llm["type"] == "ollama":
            client = ollama.Client(host="http://localhost:11434")
            # t2c_llm = OllamaEmbeddings(model=t2c_llm["model_name"], dimensions=384)
        elif t2c_llm["type"] == "openai":
            t2c_llm = OpenAILLM(model_name=t2c_llm["model_name"])



        # ----------------------------
        #  Convert query → embedding
        # ----------------------------
        # if input is a string, make it a list
        if isinstance(queries, str):
            queries = [queries]

        embeddings = []
        for q in queries:
            emb = client.embed(model=t2c_llm["model_name"], input=q, dimensions=384)  # MUST return a list[float]
            embeddings.append(emb)

        # Only supporting single-query for now
        embedding = embeddings[0]["embeddings"][0]


        # ----------------------------
        #  Query Neo4j vector index
        # ----------------------------

        cypher = """
        CALL db.index.vector.queryNodes(
            'law_index',
            10,
            $embedding
        ) YIELD node, score
        RETURN
            labels(node) AS labels,
            score AS similarity,
            apoc.map.removeKey(properties(node), 'embedding') AS properties
        """

        with self.driver.session() as session:
            session.run("""   CREATE VECTOR INDEX law_index IF NOT EXISTS
            FOR (n:Chunk)
            ON n.embedding
            OPTIONS {
                indexConfig: {
                    `vector.dimensions`: 384,
                    `vector.similarity_function`: 'cosine'
                }
            }""")
            results = session.run(cypher, embedding=embedding).data()
        return results
    
    def update_chunk_embeddings(self, llm, batch_size: int = 10):
        """
        Iterates over all CHUNK nodes, computes embeddings, and updates them.
        """
        client = ollama.Client(host="http://localhost:11434")

        with self.driver.session() as session:
            # Fetch all chunks (you can add filtering if needed)
            chunks = session.run("MATCH (n:Chunk) RETURN n.id AS id, n.text AS text")
            chunks = chunks.data()

            print(f"[INFO] Found {len(chunks)} CHUNK nodes")

            # Process in batches
            for i in tqdm(range(0, len(chunks), batch_size), total=len(chunks)//batch_size + 1):
                batch = chunks[i:i+batch_size]
                for chunk in batch:
                    text = chunk["text"]
                    node_id = chunk["id"]

                    try:
                        embedding = client.embed(model=llm["model_name"], input=text, dimensions=384)["embeddings"][0]  # MUST return a list[float]
 
                        # Update Neo4j
                        session.run(
                            "MATCH (n:Chunk {id: $id}) "
                            "SET n.embedding = $embedding",
                            id=node_id,
                            embedding=embedding
                        )
                        print(f"[INFO] Updated embedding for CHUNK id={node_id}")
                    except Exception as e:
                        print(f"[ERROR] Failed for CHUNK id={node_id}: {e}")
    def analyze_moe_file(self, moe_file_path: str, t2c_llm: Dict, gap_threshold=0.9) -> Dict:
        """
        Analyze MOE file by finding chunks that DON'T match KG nodes (gaps).
        
        Args:
            moe_file_path: Path to MOE text file
            t2c_llm: LLM config dict
            
        Returns:
            Dictionary with gaps (non-similar chunks) and compliant chunks
        """
        # Initialize chunker
        chunker = MOEChunker(chunk_size=500, chunk_overlap=50)
        
        # Chunk the file
        chunks = chunker.chunk_file(moe_file_path)
        
        # Compare each chunk
        gaps = []  # Low similarity = potential gaps
        compliant = []  # High similarity = covered by regulations
        
        print(f"\nAnalyzing {len(chunks)} chunks for compliance gaps...\n")
        
        for i, chunk in enumerate(chunks):
            if i % 10 == 0:
                print(f"Progress: {i}/{len(chunks)}")
            
            # Find similar nodes in KG
            similar_nodes = self.text_query(
                queries=chunk.text,
                t2c_llm=t2c_llm
            )
            
            # Get top similarity score
            top_score = similar_nodes[0]["similarity"] if similar_nodes else 0
            
            result = {
                "chunk_id": chunk.chunk_id,
                "chunk_text": chunk.text[:200] + "...",
                "full_text": chunk.text,
                "section": chunk.section,
                "similarity_score": top_score,
                "closest_requirement": similar_nodes[0] if similar_nodes else None
            }
            
            # Threshold: > gap_threshold = gap, <= gap_threshold = compliant
            if top_score > gap_threshold:
                gaps.append(result)
            else:
                compliant.append(result)
        
        # Sort gaps by similarity (lowest first = biggest gaps)
        gaps.sort(key=lambda x: x["similarity_score"])
        
        print(f"\n✓ Analysis complete!")
        print(f"  Gaps found: {len(gaps)} ({len(gaps)/len(chunks)*100:.1f}%)")
        print(f"  Compliant: {len(compliant)} ({len(compliant)/len(chunks)*100:.1f}%)")
        
        return {
            "total_chunks": len(chunks),
            "gaps": gaps,  # Sorted by lowest similarity first
            "compliant": compliant,
            "gap_percentage": len(gaps) / len(chunks) * 100 if chunks else 0
        }




# Example usage with AuraDB
# if __name__ == "__main__":
#     # Initialize the RAG module with AuraDB coordinates
#     rag = Neo4jKnowledgeGraphRAG(
#         neo4j_uri=os.getenv("NEO4J_URI"),  # neo4j+s://ec675010.databases.neo4j.io
#         neo4j_username=os.getenv("NEO4J_USERNAME"),  # neo4j
#         neo4j_password=os.getenv("NEO4J_PASSWORD"),  # Your password
#         neo4j_database=os.getenv("NEO4J_DATABASE", "neo4j")  # neo4j (default)
#     )
    
#     # Test the connection
#     print("\n" + "="*50)
#     print("Testing AuraDB Connection")
#     print("="*50)
#     rag.test_connection()
    
#     # Get the schema
#     print("\n" + "="*50)
#     print("Getting Database Schema")
#     print("="*50)
#     rag.get_schema()
    
#     # Example query
#     print("\n" + "="*50)
#     print("Running Example Query")
#     print("="*50)

    # result = rag.retrieve_similar_entities(
    #     query="What nodes are different from Annex",
    #     depth=1,  # Look 2 levels deep in relationships
    #     relation_type="both",  # Consider both incoming and outgoing relationships
    #     entity_label="Chunk",  # Filter for Movie entities
    #     limit=5
    # )
    
    # i = 1
    # for an in result:
    #     print(f"{i}. {an['labels']} - {an['properties']}")
    #     i += 1

#     moe = """Accountable Manager
# is responsible for the organisation's operations and approvals,
# - is responsible for ensuring that maintenance can be financed and performed in accordance with standards,
# - is responsible for the organisation's safety and quality policy,
# - is responsible for reporting to the NAA and handling findings and actions,
# - is ultimately responsible for handling all quality discrepancies and implementing corrective actions,
# - is responsible for the communication with aviation authorities required for operations."""
#     results = rag.text_query(
#         queries=[f"Find chunks that are very divergent from {moe}"],
#         t2c_llm={"type": "ollama", "model_name": "qwen3-embedding:8b"}
#     )
#     print(results)

    # Analyze MOE file
    # results = rag.analyze_moe_file(
    #     moe_file_path="data/moe_manuals/organization_moe.txt",
    #     t2c_llm={"type": "ollama", "model_name": "qwen3-embedding:8b"}
    # )

    # # Print the BIGGEST GAPS (lowest similarity = not covered by regulations)
    # print("\n" + "="*70)
    # print("TOP 10 COMPLIANCE GAPS (Lowest Similarity)")
    # print("="*70)

    # for i, gap in enumerate(results["gaps"][:10], 1):
    #     print(f"\n{i}. {gap['chunk_id']} - Similarity: {gap['similarity_score']:.3f}")
    # 
        print(f"   Section: {gap['section']}")
    #     print(f"   MOE Text: {gap['chunk_text'].replace(MOEChunker.TEMPLATE, '').strip()}")
        
    #     if gap['closest_requirement']:
    #         print(f"   Closest requirement: {gap['closest_requirement']['properties'].get('content', 'N/A')[:100]}...")
    #     else:
    #         print(f"   ⚠️  NO MATCHING REQUIREMENT FOUND")
    #     print()

    # print(f"\nSummary:")
    # print(f"  Total gaps: {len(results['gaps'])}")
    # print(f"  Gap percentage: {results['gap_percentage']:.1f}%")
    # print(f"  Compliant chunks: {len(results['compliant'])}")











    # # Print results
    # for result in results:
    #     print(f"{result['chunk_id']}: Similarity {result['top_similarity']:.2f}")
    #     print(f"  Text: {result['chunk_text']}")
    #     print()

    # rag.update_chunk_embeddings(
    #     llm={"type": "ollama", "model_name": "qwen3-embedding:8b"},
    #     batch_size=10
    # )
