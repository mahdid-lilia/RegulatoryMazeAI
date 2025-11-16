"""
Legal Document Hierarchy Parser
================================

Parses legal documents (EU regulations) into hierarchical structure using DSPy and Ollama.
Designed for creating Knowledge Graphs in Neo4j.

Features:
- Extracts document metadata (type, number, dates)
- Identifies structural elements (recitals, articles, annexes)
- Analyzes legal weight (hard law vs soft law)
- Extracts references and relationships
- Exports to Neo4j-ready format
"""

import ollama
import dspy
from typing import List, Dict, Any, Optional, Literal
from dataclasses import dataclass, field
from enum import Enum
import json
import re


class LegalWeight(Enum):
    """Enumeration of legal weight classifications."""
    HARD = "hard"
    MEDIUM_HARD = "medium_hard"
    MEDIUM = "medium"
    SOFT = "soft"
    NON_BINDING = "non_binding"
    
    def get_score(self) -> int:
        """Return numerical score for legal weight (0-10 scale)."""
        scores = {
            "hard": 10,
            "medium_hard": 7,
            "medium": 5,
            "soft": 3,
            "non_binding": 1
        }
        return scores.get(self.value, 0)


class DocumentType(Enum):
    """Types of legal documents."""
    REGULATION = "regulation"
    DIRECTIVE = "directive"
    IMPLEMENTING_REGULATION = "implementing_regulation"
    DELEGATED_REGULATION = "delegated_regulation"
    DECISION = "decision"
    RECOMMENDATION = "recommendation"


@dataclass
class LegalNode:
    """Represents a node in the legal document hierarchy."""
    id: str
    type: str  # e.g., "regulation", "article", "annex", "point", "recital"
    content: str
    legal_weight: LegalWeight
    parent_id: Optional[str] = None
    children_ids: List[str] = field(default_factory=list)
    
    # Metadata for KG properties
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # Legal characteristics
    mandatory_verbs: List[str] = field(default_factory=list)
    exemptions: List[str] = field(default_factory=list)
    references: List[str] = field(default_factory=list)
    affected_entities: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "id": self.id,
            "type": self.type,
            "content": self.content,
            "legal_weight": self.legal_weight.value,
            "legal_weight_score": self.legal_weight.get_score(),
            "parent_id": self.parent_id,
            "children_ids": self.children_ids,
            "metadata": self.metadata,
            "mandatory_verbs": self.mandatory_verbs,
            "exemptions": self.exemptions,
            "references": self.references,
            "affected_entities": self.affected_entities
        }


class OllamaLM(dspy.LM):
    """DSPy Language Model adapter for Ollama."""
    
    def __init__(self, model: str = "gpt-oss:latest", **kwargs):
        super().__init__(model=model)
        self.model = model
        self.kwargs = kwargs
        self.history = []
        self.provider = "ollama"
        
    def __call__(self, prompt=None, messages=None, **kwargs):
        """Generate completion using Ollama - compatible with DSPy adapters."""
        merged_kwargs = {**self.kwargs, **kwargs}
        
        # Handle both prompt and messages format
        if messages:
            # Convert messages to prompt format
            if isinstance(messages, list):
                prompt = "\n".join([
                    f"{msg.get('role', 'user')}: {msg.get('content', '')}" 
                    for msg in messages
                ])
            else:
                prompt = str(messages)
        
        if not prompt:
            raise ValueError("Either 'prompt' or 'messages' must be provided")
        
        try:
            response = ollama.generate(
                model=self.model,
                prompt=prompt,
                **merged_kwargs
            )
            
            completion = response['response']
            self.history.append({
                "prompt": prompt,
                "response": completion,
                "kwargs": merged_kwargs
            })
            
            # Return in format expected by DSPy
            return [completion]
            
        except Exception as e:
            print(f"Ollama generation error: {e}")
            raise
    
    def basic_request(self, prompt: str, **kwargs) -> Dict[str, Any]:
        """Basic request compatible with DSPy."""
        try:
            completions = self.__call__(prompt=prompt, **kwargs)
            return {"choices": [{"text": c} for c in completions]}
        except Exception as e:
            print(f"Basic request error: {e}")
            return {"choices": [{"text": ""}]}


class ExtractDocumentMetadata(dspy.Signature):
    """Extract metadata from legal document."""
    document_text: str = dspy.InputField(desc="Full text of the legal document")
    
    document_type: str = dspy.OutputField(desc="Type of document (regulation, directive, etc.)")
    document_number: str = dspy.OutputField(desc="Official document number (e.g., 2025/2293)")
    title: str = dspy.OutputField(desc="Document title")
    date: str = dspy.OutputField(desc="Document date")
    application_date: str = dspy.OutputField(desc="Date when document applies")
    binding_nature: str = dspy.OutputField(desc="Whether document is binding (yes/no)")


class IdentifyStructuralElements(dspy.Signature):
    """Identify structural elements in legal document."""
    document_text: str = dspy.InputField(desc="Full text of the legal document")
    
    recitals: str = dspy.OutputField(desc="JSON list of recitals with their numbers and content")
    articles: str = dspy.OutputField(desc="JSON list of articles with their numbers and content")
    annexes: str = dspy.OutputField(desc="JSON list of annexes with their identifiers and content")


class AnalyzeLegalWeight(dspy.Signature):
    """Analyze legal weight of a specific provision."""
    provision_text: str = dspy.InputField(desc="Text of the legal provision")
    context: str = dspy.InputField(desc="Context about document type and surrounding provisions")
    
    legal_weight: str = dspy.OutputField(desc="Legal weight: hard, medium_hard, medium, soft, or non_binding")
    mandatory_verbs: str = dspy.OutputField(desc="JSON list of mandatory verbs found (shall, must, etc.)")
    exemptions: str = dspy.OutputField(desc="JSON list of exemptions found (except, unless, etc.)")
    reasoning: str = dspy.OutputField(desc="Brief explanation of the weight classification")


class ExtractReferences(dspy.Signature):
    """Extract legal references from text."""
    text: str = dspy.InputField(desc="Text containing legal references")
    
    regulations: str = dspy.OutputField(desc="JSON list of regulation references")
    articles: str = dspy.OutputField(desc="JSON list of article references")
    annexes: str = dspy.OutputField(desc="JSON list of annex references")
    external_documents: str = dspy.OutputField(desc="JSON list of external document references")


class LegalDocumentHierarchyParser:
    """
    Main class for parsing legal documents into hierarchical structure using DSPy and Ollama.
    Designed for creating Knowledge Graphs in Neo4j.
    """
    
    def __init__(
        self,
        model: str = "gpt-oss:latest",
        ollama_host: Optional[str] = None
    ):
        """
        Initialize the parser with Ollama model.
        
        Args:
            model: Ollama model name (default: gpt-oss:latest)
            ollama_host: Optional Ollama host URL
        """
        self.model = model
        
        # Configure Ollama client
        if ollama_host:
            ollama.Client(host=ollama_host)
        
        # Initialize DSPy with Ollama
        self.lm = OllamaLM(model=model)
        dspy.settings.configure(lm=self.lm)
        
        # Initialize DSPy modules
        self.metadata_extractor = dspy.ChainOfThought(ExtractDocumentMetadata)
        self.structure_identifier = dspy.ChainOfThought(IdentifyStructuralElements)
        self.weight_analyzer = dspy.ChainOfThought(AnalyzeLegalWeight)
        self.reference_extractor = dspy.ChainOfThought(ExtractReferences)
        
        # Storage for parsed document
        self.nodes: Dict[str, LegalNode] = {}
        self.document_metadata: Dict[str, Any] = {}
        
    def load_document(self, file_path: str) -> str:
        """
        Load legal document from text file.
        
        Args:
            file_path: Path to the text file
            
        Returns:
            Document text as string
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                document_text = f.read()
            print(f"✓ Successfully loaded document: {file_path}")
            return document_text
        except Exception as e:
            print(f"✗ Error loading document: {e}")
            raise
    
    def extract_metadata(self, document_text: str) -> Dict[str, Any]:
        """
        Extract document metadata using DSPy.
        
        Args:
            document_text: Full document text
            
        Returns:
            Dictionary with document metadata
        """
        print("\n" + "="*60)
        print("STEP 1: Extracting Document Metadata")
        print("="*60)
        
        result = self.metadata_extractor(document_text=document_text[:5000])  # Use first 5000 chars
        
        metadata = {
            "document_type": result.document_type,
            "document_number": result.document_number,
            "title": result.title,
            "date": result.date,
            "application_date": result.application_date,
            "binding_nature": result.binding_nature
        }
        
        self.document_metadata = metadata
        
        print(f"  Document Type: {metadata['document_type']}")
        print(f"  Number: {metadata['document_number']}")
        print(f"  Title: {metadata['title'][:80]}...")
        print(f"  Binding: {metadata['binding_nature']}")
        
        return metadata
    
    def identify_structure(self, document_text: str) -> Dict[str, Any]:
        """
        Identify structural elements (recitals, articles, annexes).
        
        Args:
            document_text: Full document text
            
        Returns:
            Dictionary with structural elements
        """
        print("\n" + "="*60)
        print("STEP 2: Identifying Structural Elements")
        print("="*60)
        
        result = self.structure_identifier(document_text=document_text)
        
        try:
            structure = {
                "recitals": json.loads(result.recitals) if result.recitals.strip().startswith('[') else [],
                "articles": json.loads(result.articles) if result.articles.strip().startswith('[') else [],
                "annexes": json.loads(result.annexes) if result.annexes.strip().startswith('[') else []
            }
        except json.JSONDecodeError as e:
            print(f"  Warning: JSON parsing error, using regex fallback: {e}")
            structure = self._fallback_structure_extraction(document_text)
        
        print(f"  Found {len(structure['recitals'])} recitals")
        print(f"  Found {len(structure['articles'])} articles")
        print(f"  Found {len(structure['annexes'])} annexes")
        
        return structure
    
    def _fallback_structure_extraction(self, text: str) -> Dict[str, Any]:
        """Fallback regex-based structure extraction if LLM fails."""
        # Extract recitals
        recital_pattern = r'\((\d+)\)\s+(.*?)(?=\n\(\d+\)|\nHAS ADOPTED|$)'
        recitals = [
            {"number": m.group(1), "content": m.group(2).strip()}
            for m in re.finditer(recital_pattern, text, re.DOTALL)
        ]
        
        # Extract articles
        article_pattern = r'Article\s+(\d+)\s+(.*?)(?=\nArticle\s+\d+|ANNEX|$)'
        articles = [
            {"number": m.group(1), "content": m.group(2).strip()}
            for m in re.finditer(article_pattern, text, re.DOTALL)
        ]
        
        # Extract annexes
        # annex_pattern = r'ANNEX\s+([IVXLCDM]+)\s+(.*?)(?=\nANNEX\s+[IVXLCDM]+|$)'
        annex_pattern = r'(?i)annex\s+([IVXLCDM]+)\s+(.*?)(?=\n\s*annex\s+[IVXLCDM]+|\Z)'

        annexes = [
            {"identifier": m.group(1), "content": m.group(2).strip()}
            for m in re.finditer(annex_pattern, text, re.DOTALL)
        ]
        
        return {
            "recitals": recitals,
            "articles": articles,
            "annexes": annexes
        }
    
    def analyze_provision_weight(
        self,
        provision_text: str,
        context: str = ""
    ) -> Dict[str, Any]:
        """
        Analyze legal weight of a provision.
        
        Args:
            provision_text: Text of the provision
            context: Context about the provision
            
        Returns:
            Dictionary with weight analysis
        """
        result = self.weight_analyzer(
            provision_text=provision_text,
            context=context
        )
        
        try:
            return {
                "legal_weight": LegalWeight(result.legal_weight.lower().replace(" ", "_")),
                "mandatory_verbs": json.loads(result.mandatory_verbs) if result.mandatory_verbs.strip().startswith('[') else [],
                "exemptions": json.loads(result.exemptions) if result.exemptions.strip().startswith('[') else [],
                "reasoning": result.reasoning
            }
        except (ValueError, json.JSONDecodeError):
            # Fallback to regex analysis
            return self._fallback_weight_analysis(provision_text)
    
    def _fallback_weight_analysis(self, text: str) -> Dict[str, Any]:
        """Fallback weight analysis using regex patterns."""
        mandatory_verbs = re.findall(r'\b(shall|must|required|mandatory)\b', text, re.IGNORECASE)
        exemptions = re.findall(r'\b(except|unless|exempted|not required)\b', text, re.IGNORECASE)
        
        # Determine weight based on patterns
        if mandatory_verbs and not exemptions:
            weight = LegalWeight.HARD
        elif mandatory_verbs and exemptions:
            weight = LegalWeight.MEDIUM_HARD
        elif "may" in text.lower():
            weight = LegalWeight.SOFT
        else:
            weight = LegalWeight.MEDIUM
        
        return {
            "legal_weight": weight,
            "mandatory_verbs": list(set(mandatory_verbs)),
            "exemptions": list(set(exemptions)),
            "reasoning": "Fallback regex analysis"
        }
    
    def extract_references(self, text: str) -> Dict[str, List[str]]:
        """
        Extract legal references from text.
        
        Args:
            text: Text containing references
            
        Returns:
            Dictionary with categorized references
        """
        result = self.reference_extractor(text=text)
        
        try:
            return {
                "regulations": json.loads(result.regulations) if result.regulations.strip().startswith('[') else [],
                "articles": json.loads(result.articles) if result.articles.strip().startswith('[') else [],
                "annexes": json.loads(result.annexes) if result.annexes.strip().startswith('[') else [],
                "external_documents": json.loads(result.external_documents) if result.external_documents.strip().startswith('[') else []
            }
        except json.JSONDecodeError:
            return self._fallback_reference_extraction(text)
    
    def _fallback_reference_extraction(self, text: str) -> Dict[str, List[str]]:
        """Fallback reference extraction using regex."""
        regulation_pattern = r'Regulation\s+\(EU\)\s+(?:No\s+)?(\d+/\d+)'
        article_pattern = r'Article\s+(\d+(?:\(\d+\))?)'
        annex_pattern = r'Annex\s+([IVXLCDM]+)'
        
        return {
            "regulations": re.findall(regulation_pattern, text),
            "articles": re.findall(article_pattern, text),
            "annexes": re.findall(annex_pattern, text),
            "external_documents": []
        }
    
    def create_hierarchy_node(
        self,
        node_id: str,
        node_type: str,
        content: str,
        parent_id: Optional[str] = None,
        context: str = ""
    ) -> LegalNode:
        """
        Create a hierarchical node with legal analysis.
        
        Args:
            node_id: Unique identifier for the node
            node_type: Type of node (regulation, article, annex, etc.)
            content: Content of the node
            parent_id: Parent node ID
            context: Context for weight analysis
            
        Returns:
            LegalNode object
        """
        # Analyze legal weight
        weight_analysis = self.analyze_provision_weight(content, context)
        
        # Extract references
        references_data = self.extract_references(content)
        
        # Create node
        node = LegalNode(
            id=node_id,
            type=node_type,
            content=content,
            legal_weight=weight_analysis["legal_weight"],
            parent_id=parent_id,
            mandatory_verbs=weight_analysis["mandatory_verbs"],
            exemptions=weight_analysis["exemptions"],
            references=references_data["regulations"] + references_data["articles"],
            metadata={
                "weight_reasoning": weight_analysis["reasoning"],
                "all_references": references_data
            }
        )
        
        # Add to nodes dictionary
        self.nodes[node_id] = node
        
        # Update parent's children
        if parent_id and parent_id in self.nodes:
            self.nodes[parent_id].children_ids.append(node_id)
        
        return node
    
    def parse_document(self, file_path: str) -> Dict[str, Any]:
        """
        Main parsing method - orchestrates the entire parsing process.
        
        Args:
            file_path: Path to the legal document
            
        Returns:
            Dictionary with complete hierarchical structure
        """
        print("\n" + "="*60)
        print("LEGAL DOCUMENT HIERARCHY PARSER")
        print("="*60)
        
        # Load document
        document_text = self.load_document(file_path)
        
        # Extract metadata
        metadata = self.extract_metadata(document_text)
        
        # Create root node (the regulation itself)
        root_id = f"reg_{metadata.get('document_number', 'unknown').replace('/', '_')}"
        root_node = self.create_hierarchy_node(
            node_id=root_id,
            node_type="regulation",
            content=metadata.get('title', ''),
            context=f"Document type: {metadata.get('document_type', '')}"
        )
        root_node.metadata.update(metadata)
        
        # Identify structure
        structure = self.identify_structure(document_text)
        
        # Process recitals
        print("\n" + "="*60)
        print("STEP 3: Processing Recitals")
        print("="*60)
        for recital in structure["recitals"]:
            recital_id = f"{root_id}_recital_{recital['number']}"
            self.create_hierarchy_node(
                node_id=recital_id,
                node_type="recital",
                content=recital["content"],
                parent_id=root_id,
                context="Recitals are explanatory and non-binding"
            )
        print(f"  Processed {len(structure['recitals'])} recitals")
        
        # Process articles
        print("\n" + "="*60)
        print("STEP 4: Processing Articles")
        print("="*60)
        for article in structure["articles"]:
            article_id = f"{root_id}_article_{article['number']}"
            self.create_hierarchy_node(
                node_id=article_id,
                node_type="article",
                content=article["content"],
                parent_id=root_id,
                context="Articles are operative provisions with binding force"
            )
        print(f"  Processed {len(structure['articles'])} articles")
        
        # Process annexes
        print("\n" + "="*60)
        print("STEP 5: Processing Annexes")
        print("="*60)
        for annex in structure["annexes"]:
            annex_id = f"{root_id}_annex_{annex['identifier']}"
            self.create_hierarchy_node(
                node_id=annex_id,
                node_type="annex",
                content=annex["content"][:1000],  # Limit content for analysis
                parent_id=root_id,
                context="Annexes contain detailed technical requirements"
            )
        print(f"  Processed {len(structure['annexes'])} annexes")
        
        print("\n" + "="*60)
        print("PARSING COMPLETE")
        print("="*60)
        print(f"  Total nodes created: {len(self.nodes)}")
        
        return self.get_hierarchy_structure()
    
    def get_hierarchy_structure(self) -> Dict[str, Any]:
        """
        Get the complete hierarchical structure.
        
        Returns:
            Dictionary with full hierarchy and metadata
        """
        return {
            "metadata": self.document_metadata,
            "nodes": {node_id: node.to_dict() for node_id, node in self.nodes.items()},
            "statistics": self._calculate_statistics()
        }
    
    def _calculate_statistics(self) -> Dict[str, Any]:
        """Calculate statistics about the parsed document."""
        weight_distribution = {}
        for node in self.nodes.values():
            weight = node.legal_weight.value
            weight_distribution[weight] = weight_distribution.get(weight, 0) + 1
        
        return {
            "total_nodes": len(self.nodes),
            "weight_distribution": weight_distribution,
            "avg_weight_score": sum(n.legal_weight.get_score() for n in self.nodes.values()) / len(self.nodes) if self.nodes else 0,
            "node_types": {node_type: sum(1 for n in self.nodes.values() if n.type == node_type) for node_type in set(n.type for n in self.nodes.values())}
        }
    
    def export_to_json(self, output_path: str) -> None:
        """
        Export parsed hierarchy to JSON file.
        
        Args:
            output_path: Path for output JSON file
        """
        hierarchy = self.get_hierarchy_structure()
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(hierarchy, f, indent=2, ensure_ascii=False)
        
        print(f"\n✓ Hierarchy exported to: {output_path}")
    
    def export_for_neo4j(self, output_path: str) -> None:
        """
        Export in Neo4j-ready format with nodes and relationships.
        
        Args:
            output_path: Path for output JSON file
        """
        nodes = []
        relationships = []
        
        for node_id, node in self.nodes.items():
            # Create node
            nodes.append({
                "id": node_id,
                "labels": [node.type.upper()],
                "properties": {
                    "content": node.content[:500],  # Limit for Neo4j
                    "legal_weight": node.legal_weight.value,
                    "legal_weight_score": node.legal_weight.get_score(),
                    "mandatory_verbs": node.mandatory_verbs,
                    "exemptions": node.exemptions,
                    **node.metadata
                }
            })
            
            # Create PARENT relationship
            if node.parent_id:
                relationships.append({
                    "type": "CHILD_OF",
                    "start": node_id,
                    "end": node.parent_id,
                    "properties": {}
                })
            
            # Create REFERENCES relationships
            for ref in node.references:
                relationships.append({
                    "type": "REFERENCES",
                    "start": node_id,
                    "end": ref,
                    "properties": {}
                })
        
        output = {
            "nodes": nodes,
            "relationships": relationships,
            "metadata": self.document_metadata,
            "statistics": self._calculate_statistics()
        }
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        
        print(f"\n✓ Neo4j-ready data exported to: {output_path}")


# Example usage
if __name__ == "__main__":
    # Initialize parser
    parser = LegalDocumentHierarchyParser(
        model="gpt-oss:latest"
    )
    
    # Parse document
    input_file = "legal_document.txt"
    hierarchy = parser.parse_document(input_file)
    
    # Export results
    parser.export_to_json("legal_hierarchy.json")
    parser.export_for_neo4j("legal_hierarchy_neo4j.json")
    
    # Print summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    stats = hierarchy["statistics"]
    print(f"Total nodes: {stats['total_nodes']}")
    print(f"Average legal weight: {stats['avg_weight_score']:.2f}/10")
    print(f"\nWeight distribution:")
    for weight, count in stats['weight_distribution'].items():
        print(f"  {weight}: {count}")
    print(f"\nNode types:")
    for node_type, count in stats['node_types'].items():
        print(f"  {node_type}: {count}")