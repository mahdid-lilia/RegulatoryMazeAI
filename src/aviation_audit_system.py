# """
# AI-Assisted Aviation Audit System for EASA Part-145 Compliance
# ================================================================

# This system creates a Knowledge Graph from aviation regulations and audits 
# maintenance organization manuals (MOE) against regulatory requirements.

# Architecture:
# 1. Legal KG Builder: Parses regulations into Neo4j Knowledge Graph
# 2. MOE Ingestion: Processes organization manuals
# 3. Gap Analysis: Identifies compliance gaps using KG similarity
# 4. Report Generation: Creates comprehensive audit reports
# """

# import os
# import ollama
# import dspy
# from typing import List, Dict, Any, Optional, Tuple
# from dataclasses import dataclass, field
# from enum import Enum
# import json
# import re
# from datetime import datetime
# from dotenv import load_dotenv
# from langchain_neo4j import Neo4jGraph

# load_dotenv()


# # ==================== ENUMS AND DATA CLASSES ====================

# class ComplianceStatus(Enum):
#     """Compliance status levels."""
#     COMPLIANT = "compliant"
#     PARTIALLY_COMPLIANT = "partially_compliant"
#     NON_COMPLIANT = "non_compliant"
#     NOT_ADDRESSED = "not_addressed"
#     UNCLEAR = "unclear"


# class RequirementType(Enum):
#     """Types of regulatory requirements."""
#     HARD_LAW = "hard_law"  # EU Regulation
#     AMC = "amc"  # Acceptable Means of Compliance
#     GM = "gm"  # Guidance Material
#     PROCEDURE = "procedure"
#     STANDARD = "standard"


# @dataclass
# class GapFinding:
#     """Represents a compliance gap found during audit."""
#     requirement_id: str
#     requirement_text: str
#     requirement_type: RequirementType
#     compliance_status: ComplianceStatus
#     moe_section: Optional[str]
#     moe_content: Optional[str]
#     gap_description: str
#     severity: str  # "critical", "major", "minor", "observation"
#     recommendations: List[str]
#     references: List[str] = field(default_factory=list)
    
#     def to_dict(self) -> Dict[str, Any]:
#         return {
#             "requirement_id": self.requirement_id,
#             "requirement_text": self.requirement_text,
#             "requirement_type": self.requirement_type.value,
#             "compliance_status": self.compliance_status.value,
#             "moe_section": self.moe_section,
#             "moe_content": self.moe_content,
#             "gap_description": self.gap_description,
#             "severity": self.severity,
#             "recommendations": self.recommendations,
#             "references": self.references
#         }


# @dataclass
# class AuditReport:
#     """Complete audit report."""
#     organization_name: str
#     audit_date: str
#     regulation_version: str
#     moe_version: str
#     overall_compliance_score: float
#     total_requirements: int
#     compliant_count: int
#     gaps: List[GapFinding]
#     summary: str
#     auditor_questions: List[str]
    
#     def to_dict(self) -> Dict[str, Any]:
#         return {
#             "organization_name": self.organization_name,
#             "audit_date": self.audit_date,
#             "regulation_version": self.regulation_version,
#             "moe_version": self.moe_version,
#             "overall_compliance_score": self.overall_compliance_score,
#             "total_requirements": self.total_requirements,
#             "compliant_count": self.compliant_count,
#             "non_compliant_count": len([g for g in self.gaps if g.compliance_status == ComplianceStatus.NON_COMPLIANT]),
#             "gaps": [g.to_dict() for g in self.gaps],
#             "summary": self.summary,
#             "auditor_questions": self.auditor_questions
#         }


# # ==================== DSPY SIGNATURES ====================

# class ExtractMOEStructure(dspy.Signature):
#     """Extract structure from MOE manual."""
#     moe_text: str = dspy.InputField(desc="MOE manual text")
    
#     sections: str = dspy.OutputField(desc="JSON list of sections with titles and content")
#     organization_info: str = dspy.OutputField(desc="JSON with organization name, approval number, etc.")


# class IdentifyRequirementInMOE(dspy.Signature):
#     """Check if a requirement is addressed in MOE."""
#     requirement_text: str = dspy.InputField(desc="Regulatory requirement text")
#     moe_section: str = dspy.InputField(desc="Relevant MOE section content")
    
#     is_addressed: str = dspy.OutputField(desc="yes or no")
#     compliance_status: str = dspy.OutputField(desc="compliant, partially_compliant, non_compliant, or not_addressed")
#     evidence: str = dspy.OutputField(desc="Specific text from MOE showing compliance")
#     gap_description: str = dspy.OutputField(desc="Description of any gaps or missing elements")


# class AssessGapSeverity(dspy.Signature):
#     """Assess severity of a compliance gap."""
#     requirement_text: str = dspy.InputField(desc="Regulatory requirement")
#     gap_description: str = dspy.InputField(desc="Description of the gap")
#     requirement_type: str = dspy.InputField(desc="Type: hard_law, amc, or gm")
    
#     severity: str = dspy.OutputField(desc="critical, major, minor, or observation")
#     justification: str = dspy.OutputField(desc="Explanation of severity rating")
#     recommendations: str = dspy.OutputField(desc="JSON list of recommended actions")


# class GenerateAuditorQuestions(dspy.Signature):
#     """Generate verification questions for auditors."""
#     requirement_text: str = dspy.InputField(desc="Regulatory requirement")
#     moe_content: str = dspy.InputField(desc="Related MOE content")
#     gap_description: str = dspy.InputField(desc="Any identified gaps")
    
#     questions: str = dspy.OutputField(desc="JSON list of questions auditor should ask during on-site visit")


# class CompareRegulationVersions(dspy.Signature):
#     """Compare two versions of regulations."""
#     old_version_text: str = dspy.InputField(desc="Previous regulation version")
#     new_version_text: str = dspy.InputField(desc="Current regulation version")
    
#     changes: str = dspy.OutputField(desc="JSON list of changes with descriptions")
#     impact: str = dspy.OutputField(desc="Impact assessment: high, medium, or low")


# # ==================== OLLAMA LM ADAPTER ====================

# class OllamaLM(dspy.LM):
#     """DSPy Language Model adapter for Ollama."""
    
#     def __init__(self, model: str = "gpt-oss:latest", **kwargs):
#         super().__init__(model=model)
#         self.model = model
#         self.kwargs = kwargs
#         self.history = []
#         self.provider = "ollama"
        
#     def __call__(self, prompt=None, messages=None, **kwargs):
#         """Generate completion using Ollama - compatible with DSPy adapters."""
#         merged_kwargs = {**self.kwargs, **kwargs}
        
#         # Handle both prompt and messages format
#         if messages:
#             # Convert messages to prompt format
#             if isinstance(messages, list):
#                 prompt = "\n".join([
#                     f"{msg.get('role', 'user')}: {msg.get('content', '')}" 
#                     for msg in messages
#                 ])
#             else:
#                 prompt = str(messages)
        
#         if not prompt:
#             raise ValueError("Either 'prompt' or 'messages' must be provided")
        
#         try:
#             response = ollama.generate(
#                 model=self.model,
#                 prompt=prompt,
#                 **merged_kwargs
#             )
            
#             completion = response['response']
#             self.history.append({
#                 "prompt": prompt,
#                 "response": completion,
#                 "kwargs": merged_kwargs
#             })
            
#             # Return in format expected by DSPy
#             return [completion]
            
#         except Exception as e:
#             print(f"Ollama generation error: {e}")
#             raise
    
#     def basic_request(self, prompt: str, **kwargs) -> Dict[str, Any]:
#         """Basic request compatible with DSPy."""
#         try:
#             completions = self.__call__(prompt=prompt, **kwargs)
#             return {"choices": [{"text": c} for c in completions]}
#         except Exception as e:
#             print(f"Basic request error: {e}")
#             return {"choices": [{"text": ""}]}


# # ==================== LEGAL KG BUILDER ====================

# class LegalKnowledgeGraphBuilder:
#     """
#     Builds Knowledge Graph from aviation regulations in Neo4j.
#     Parses EASA Part-145, AMC, and GM into structured nodes and relationships.
#     """
    
#     def __init__(
#         self,
#         neo4j_uri: str,
#         neo4j_username: str,
#         neo4j_password: str,
#         neo4j_database: str = "neo4j"
#     ):
#         self.graph = Neo4jGraph(
#             url=neo4j_uri,
#             username=neo4j_username,
#             password=neo4j_password,
#             database=neo4j_database
#         )
#         print("✓ Connected to Neo4j for Legal KG")
    
#     def clear_graph(self):
#         """Clear existing graph data."""
#         self.graph.query("MATCH (n) DETACH DELETE n")
#         print("✓ Graph cleared")
    
#     def create_regulation_node(
#         self,
#         reg_id: str,
#         reg_type: str,
#         content: str,
#         legal_weight: str,
#         parent_id: Optional[str] = None,
#         metadata: Optional[Dict] = None
#         ) -> str:
#         """Create a regulation node in Neo4j."""
#         metadata = metadata or {}
        
#         cypher = """
#         CREATE (r:Requirement {
#             id: $reg_id,
#             type: $reg_type,
#             content: $content,
#             legal_weight: $legal_weight,
#             parent_id: $parent_id,
#             created_at: datetime(),
#             metadata: $metadata
#         })
#         RETURN r.id as id
#         """
        
#         result = self.graph.query(
#             cypher,
#             params={
#                 "reg_id": reg_id,
#                 "reg_type": reg_type,
#                 "content": content,
#                 "legal_weight": legal_weight,
#                 "parent_id": parent_id,
#                 "metadata": json.dumps(metadata)
#             }
#         )
        
#         # Create parent relationship if exists
#         if parent_id:
#             self.graph.query("""
#                 MATCH (child:Requirement {id: $child_id})
#                 MATCH (parent:Requirement {id: $parent_id})
#                 CREATE (child)-[:CHILD_OF]->(parent)
#             """, params={"child_id": reg_id, "parent_id": parent_id})
        
#         return result[0]['id'] if result else reg_id
    
#     def create_reference_relationship(self, from_id: str, to_id: str):
#         """Create reference relationship between requirements."""
#         self.graph.query("""
#             MATCH (from:Requirement {id: $from_id})
#             MATCH (to:Requirement {id: $to_id})
#             MERGE (from)-[:REFERENCES]->(to)
#         """, params={"from_id": from_id, "to_id": to_id})
    
#     def load_regulation_from_hierarchy(self, hierarchy_json_path: str):
#         """Load parsed legal hierarchy into Neo4j."""
#         with open(hierarchy_json_path, 'r') as f:
#             data = json.load(f)
        
#         nodes = data.get('nodes', {})
        
#         print(f"\nLoading {len(nodes)} nodes into Neo4j...")
        
#         for node in nodes:
#             node_id = node['id']
#             node_data = node['properties']
#             self.create_regulation_node(
#                 reg_id=node_id,
#                 reg_type=node_data['document_type'],
#                 content=node_data['content'],
#                 legal_weight=node_data['legal_weight'],
#                 metadata={

#                 }
#             )
            
#             # Create reference relationships
#             for ref in node_data.get('all_references', []):
#                 try:
#                     self.create_reference_relationship(node_id, ref)
#                 except:
#                     pass  # Reference might not exist yet
        
#         print("✓ Legal KG loaded successfully")
    
#     def get_all_requirements(
#         self,
#         requirement_type: Optional[str] = None,
#         min_legal_weight: int = 0
#     ) -> List[Dict[str, Any]]:
#         """Get all requirements from KG with optional filters."""
#         filters = []
#         if requirement_type:
#             filters.append(f"r.type = '{requirement_type}'")
#         if min_legal_weight > 0:
#             filters.append(f"toInteger(r.metadata.legal_weight_score) >= {min_legal_weight}")
        
#         where_clause = " AND ".join(filters) if filters else "1=1"
        
#         cypher = f"""
#         MATCH (r:Requirement)
#         WHERE {where_clause}
#         RETURN r.id as id, r.type as type, r.content as content, 
#                r.legal_weight as legal_weight, r.metadata as metadata
#         ORDER BY r.id
#         """
        
#         return self.graph.query(cypher)
    
#     def find_similar_requirements(
#         self,
#         query_text: str,
#         depth: int = 2,
#         limit: int = 10
#     ) -> List[Dict[str, Any]]:
#         """Find requirements similar to query using graph structure."""
#         # This is a simplified version - in production, use vector similarity
#         cypher = """
#         MATCH (r:Requirement)
#         WHERE toLower(r.content) CONTAINS toLower($query)
#         OPTIONAL MATCH (r)-[:CHILD_OF*1..2]->(parent:Requirement)
#         OPTIONAL MATCH (r)<-[:CHILD_OF]-(child:Requirement)
#         RETURN r.id as id, r.content as content, r.type as type,
#                r.legal_weight as legal_weight,
#                collect(DISTINCT parent.id) as parent_ids,
#                collect(DISTINCT child.id) as child_ids
#         LIMIT $limit
#         """
        
#         return self.graph.query(cypher, params={"query": query_text, "limit": limit})


# # ==================== MOE ANALYZER ====================

# class MOEAnalyzer:
#     """
#     Analyzes Maintenance Organization Exposition (MOE) manuals.
#     Extracts structure, identifies requirements, and compares against regulations.
#     """
    
#     def __init__(self, model: str = "gpt-oss:latest"):
#         self.lm = OllamaLM(model=model)
#         dspy.settings.configure(lm=self.lm)
        
#         # Initialize DSPy modules
#         self.structure_extractor = dspy.ChainOfThought(ExtractMOEStructure)
        
#     def load_moe(self, file_path: str) -> str:
#         """Load MOE manual from file."""
#         with open(file_path, 'r', encoding='utf-8') as f:
#             return f.read()
    
#     def extract_structure(self, moe_text: str) -> Dict[str, Any]:
#         """Extract structure from MOE manual."""
#         print("\n" + "="*60)
#         print("Extracting MOE Structure")
#         print("="*60)
        
#         result = self.structure_extractor(moe_text=moe_text[:10000])
        
#         try:
#             structure = {
#                 "sections": json.loads(result.sections) if result.sections.strip().startswith('[') else [],
#                 "organization_info": json.loads(result.organization_info) if result.organization_info.strip().startswith('{') else {}
#             }
#         except json.JSONDecodeError:
#             # Fallback regex extraction
#             structure = self._fallback_structure_extraction(moe_text)
        
#         print(f"✓ Found {len(structure['sections'])} sections")
#         return structure
    
#     def _fallback_structure_extraction(self, text: str) -> Dict[str, Any]:
#         """Fallback structure extraction using regex."""
#         # Extract sections (common patterns in MOE manuals)
#         section_pattern = r'(?:Chapter|Section|Part)\s+(\d+(?:\.\d+)*)[:\s]+([^\n]+)\n(.*?)(?=(?:Chapter|Section|Part)\s+\d+|$)'
#         sections = []
        
#         for match in re.finditer(section_pattern, text, re.DOTALL | re.IGNORECASE):
#             sections.append({
#                 "number": match.group(1),
#                 "title": match.group(2).strip(),
#                 "content": match.group(3).strip()[:2000]  # Limit content
#             })
        
#         # Extract org info
#         org_info = {}
#         org_patterns = {
#             "name": r'Organization[:\s]+([^\n]+)',
#             "approval": r'Approval\s+(?:Number|No)[:\s]+([^\n]+)',
#             "location": r'Location[:\s]+([^\n]+)'
#         }
        
#         for key, pattern in org_patterns.items():
#             match = re.search(pattern, text, re.IGNORECASE)
#             if match:
#                 org_info[key] = match.group(1).strip()
        
#         return {"sections": sections, "organization_info": org_info}


# # ==================== GAP ANALYZER ====================

# class ComplianceGapAnalyzer:
#     """
#     Analyzes compliance gaps between MOE and regulatory requirements.
#     Uses KG similarity and LLM analysis.
#     """
    
#     def __init__(
#         self,
#         kg_builder: LegalKnowledgeGraphBuilder,
#         model: str = "gpt-oss:latest",
    
#     ):
#         self.kg = kg_builder
#         self.lm = OllamaLM(model=model)
#         dspy.settings.configure(lm=self.lm)
        
#         # Initialize DSPy modules
#         self.requirement_checker = dspy.ChainOfThought(IdentifyRequirementInMOE)
#         self.severity_assessor = dspy.ChainOfThought(AssessGapSeverity)
#         self.question_generator = dspy.ChainOfThought(GenerateAuditorQuestions)
    
#     def analyze_moe_against_requirements(
#         self,
#         moe_structure: Dict[str, Any],
#         requirement_type: Optional[str] = None
#     ) -> List[GapFinding]:
#         """Analyze MOE against all regulatory requirements."""
#         print("\n" + "="*60)
#         print("Analyzing MOE Against Requirements")
#         print("="*60)
        
#         # Get all requirements from KG
#         requirements = self.kg.get_all_requirements(
#             requirement_type=requirement_type,
#             min_legal_weight=5  # Focus on medium to hard requirements
#         )
        
#         print(f"Analyzing {len(requirements)} requirements...")
        
#         gaps = []
#         moe_sections = moe_structure['sections']
        
#         for idx, req in enumerate(requirements):
#             if idx % 10 == 0:
#                 print(f"  Progress: {idx}/{len(requirements)}")
            
#             # Find most relevant MOE section
#             relevant_section = self._find_relevant_moe_section(
#                 req['content'],
#                 moe_sections
#             )
            
#             # Check compliance
#             gap = self._check_requirement_compliance(
#                 requirement=req,
#                 moe_section=relevant_section
#             )
            
#             if gap:
#                 gaps.append(gap)
        
#         print(f"✓ Found {len(gaps)} compliance gaps")
#         return gaps
    
#     def _find_relevant_moe_section(
#         self,
#         requirement_text: str,
#         moe_sections: List[Dict]
#     ) -> Optional[Dict]:
#         """Find most relevant MOE section for a requirement."""
#         # Simple keyword matching - in production, use embeddings
#         keywords = set(re.findall(r'\b\w{4,}\b', requirement_text.lower()))
        
#         best_match = None
#         best_score = 0
        
#         for section in moe_sections:
#             section_text = (section.get('title', '') + ' ' + section.get('content', '')).lower()
#             section_keywords = set(re.findall(r'\b\w{4,}\b', section_text))
            
#             overlap = len(keywords & section_keywords)
#             if overlap > best_score:
#                 best_score = overlap
#                 best_match = section
        
#         return best_match if best_score > 0 else None
    
#     def _check_requirement_compliance(
#         self,
#         requirement: Dict[str, Any],
#         moe_section: Optional[Dict]
#     ) -> Optional[GapFinding]:
#         """Check if a requirement is compliant in MOE."""
#         if not moe_section:
#             return self._create_gap_finding(
#                 requirement=requirement,
#                 moe_section=None,
#                 compliance_status=ComplianceStatus.NOT_ADDRESSED,
#                 gap_description="Requirement not addressed in MOE"
#             )
        
#         # Use LLM to check compliance
#         result = self.requirement_checker(
#             requirement_text=requirement['content'][:1000],
#             moe_section=moe_section['content'][:1000]
#         )
        
#         compliance_map = {
#             "compliant": ComplianceStatus.COMPLIANT,
#             "partially_compliant": ComplianceStatus.PARTIALLY_COMPLIANT,
#             "non_compliant": ComplianceStatus.NON_COMPLIANT,
#             "not_addressed": ComplianceStatus.NOT_ADDRESSED
#         }
        
#         compliance_status = compliance_map.get(
#             result.compliance_status.lower().replace(" ", "_"),
#             ComplianceStatus.UNCLEAR
#         )
        
#         # Only create gap finding if not fully compliant
#         if compliance_status != ComplianceStatus.COMPLIANT:
#             return self._create_gap_finding(
#                 requirement=requirement,
#                 moe_section=moe_section,
#                 compliance_status=compliance_status,
#                 gap_description=result.gap_description,
#                 evidence=result.evidence
#             )
        
#         return None
    
#     def _create_gap_finding(
#         self,
#         requirement: Dict[str, Any],
#         moe_section: Optional[Dict],
#         compliance_status: ComplianceStatus,
#         gap_description: str,
#         evidence: str = ""
#     ) -> GapFinding:
#         """Create a gap finding with severity assessment."""
#         # Determine requirement type
#         req_type_map = {
#             "hard_law": RequirementType.HARD_LAW,
#             "amc": RequirementType.AMC,
#             "gm": RequirementType.GM
#         }
#         req_type = req_type_map.get(
#             requirement.get('legal_weight', 'hard_law'),
#             RequirementType.HARD_LAW
#         )
        
#         # Assess severity
#         severity_result = self.severity_assessor(
#             requirement_text=requirement['content'][:500],
#             gap_description=gap_description,
#             requirement_type=req_type.value
#         )
        
#         try:
#             recommendations = json.loads(severity_result.recommendations)
#         except:
#             recommendations = [severity_result.recommendations]
        
#         return GapFinding(
#             requirement_id=requirement['id'],
#             requirement_text=requirement['content'][:500],
#             requirement_type=req_type,
#             compliance_status=compliance_status,
#             moe_section=moe_section['title'] if moe_section else None,
#             moe_content=evidence or (moe_section['content'][:200] if moe_section else None),
#             gap_description=gap_description,
#             severity=severity_result.severity.lower(),
#             recommendations=recommendations,
#             references=[]
#         )
    
#     def generate_auditor_questions(
#         self,
#         gaps: List[GapFinding]
#     ) -> List[str]:
#         """Generate questions for auditors to verify during on-site visits."""
#         print("\n" + "="*60)
#         print("Generating Auditor Verification Questions")
#         print("="*60)
        
#         all_questions = []
        
#         # Focus on critical and major gaps
#         priority_gaps = [g for g in gaps if g.severity in ["critical", "major"]]
        
#         for gap in priority_gaps[:20]:  # Limit to top 20
#             result = self.question_generator(
#                 requirement_text=gap.requirement_text,
#                 moe_content=gap.moe_content or "Not addressed",
#                 gap_description=gap.gap_description
#             )
            
#             try:
#                 questions = json.loads(result.questions)
#                 all_questions.extend(questions)
#             except:
#                 all_questions.append(result.questions)
        
#         print(f"✓ Generated {len(all_questions)} verification questions")
#         return all_questions


# # ==================== MAIN AUDIT SYSTEM ====================

# class AviationAuditSystem:
#     """
#     Complete AI-assisted audit system for EASA Part-145 compliance.
#     Orchestrates the entire audit workflow.
#     """
    
#     def __init__(
#         self,
#         neo4j_uri: str,
#         neo4j_username: str,
#         neo4j_password: str,
#         neo4j_database: str = "neo4j",
#         model: str = "gpt-oss:latest"
#     ):
#         print("\n" + "="*70)
#         print("AVIATION AUDIT SYSTEM - INITIALIZATION")
#         print("="*70)
        
#         self.kg_builder = LegalKnowledgeGraphBuilder(
#             neo4j_uri, neo4j_username, neo4j_password, neo4j_database
#         )
#         self.moe_analyzer = MOEAnalyzer(model=model)
#         self.gap_analyzer = ComplianceGapAnalyzer(self.kg_builder, model=model)
    
#     def load_regulation_into_kg(self, regulation_hierarchy_path: str):
#         """Load parsed regulation into Knowledge Graph."""
#         print("\n" + "="*70)
#         print("STEP 1: Loading Regulation into Knowledge Graph")
#         print("="*70)
        
#         self.kg_builder.load_regulation_from_hierarchy(regulation_hierarchy_path)
    
#     def audit_moe(
#         self,
#         moe_file_path: str,
#         organization_name: str,
#         regulation_version: str,
#         moe_version: str
#     ) -> AuditReport:
#         """
#         Perform complete audit of MOE manual.
        
#         Args:
#             moe_file_path: Path to MOE manual
#             organization_name: Name of organization
#             regulation_version: Version of regulation used
#             moe_version: Version of MOE manual
            
#         Returns:
#             Complete audit report
#         """
#         print("\n" + "="*70)
#         print(f"AUDITING: {organization_name}")
#         print("="*70)
        
#         # Step 2: Load and analyze MOE
#         print("\n" + "="*70)
#         print("STEP 2: Loading and Analyzing MOE")
#         print("="*70)
        
#         moe_text = self.moe_analyzer.load_moe(moe_file_path)
#         moe_structure = self.moe_analyzer.extract_structure(moe_text)
        
#         # Step 3: Identify compliance gaps
#         print("\n" + "="*70)
#         print("STEP 3: Identifying Compliance Gaps")
#         print("="*70)
        
#         gaps = self.gap_analyzer.analyze_moe_against_requirements(moe_structure)
        
#         # Step 4: Generate auditor questions
#         auditor_questions = self.gap_analyzer.generate_auditor_questions(gaps)
        
#         # Step 5: Calculate compliance metrics
#         print("\n" + "="*70)
#         print("STEP 4: Calculating Compliance Metrics")
#         print("="*70)
        
#         total_requirements = len(self.kg_builder.get_all_requirements(min_legal_weight=5))
#         compliant_count = total_requirements - len(gaps)
#         compliance_score = (compliant_count / total_requirements * 100) if total_requirements > 0 else 0
        
#         # Generate summary
#         summary = self._generate_audit_summary(
#             organization_name, gaps, compliance_score, total_requirements
#         )
        
#         report = AuditReport(
#             organization_name=organization_name,
#             audit_date=datetime.now().strftime("%Y-%m-%d"),
#             regulation_version=regulation_version,
#             moe_version=moe_version,
#             overall_compliance_score=compliance_score,
#             total_requirements=total_requirements,
#             compliant_count=compliant_count,
#             gaps=gaps,
#             summary=summary,
#             auditor_questions=auditor_questions
#         )
        
#         print("\n" + "="*70)
#         print("AUDIT COMPLETE")
#         print("="*70)
#         print(f"Overall Compliance: {compliance_score:.1f}%")
#         print(f"Total Gaps Found: {len(gaps)}")
#         print(f"  Critical: {sum(1 for g in gaps if g.severity == 'critical')}")
#         print(f"  Major: {sum(1 for g in gaps if g.severity == 'major')}")
#         print(f"  Minor: {sum(1 for g in gaps if g.severity == 'minor')}")
        
#         return report
    
#     def _generate_audit_summary(
#         self,
#         org_name: str,
#         gaps: List[GapFinding],
#         compliance_score: float,
#         total_reqs: int
#     ) -> str:
#         """Generate executive summary of audit."""
#         critical_gaps = [g for g in gaps if g.severity == "critical"]
#         major_gaps = [g for g in gaps if g.severity == "major"]
        
#         summary = f"""
# EXECUTIVE SUMMARY - {org_name}

# Overall Compliance Score: {compliance_score:.1f}%
# Total Requirements Analyzed: {total_reqs}
# Total Gaps Identified: {len(gaps)}

# Severity Breakdown:
# - Critical: {len(critical_gaps)}
# - Major: {len(major_gaps)}
# - Minor: {len([g for g in gaps if g.severity == 'minor'])}
# - Observations: {len([g for g in gaps if g.severity == 'observation'])}

# Key Findings:
# """
        
#         if critical_gaps:
#             summary += "\nCRITICAL GAPS:\n"
#             for gap in critical_gaps[:3]:
#                 summary += f"- {gap.gap_description[:100]}...\n"
        
#         if major_gaps:
#             summary += "\nMAJOR GAPS:\n"
#             for gap in major_gaps[:3]:
#                 summary += f"- {gap.gap_description[:100]}...\n"
        
#         return summary
    
#     def export_report(self, report: AuditReport, output_path: str):
#         """Export audit report to JSON."""
#         with open(output_path, 'w', encoding='utf-8') as f:
#             json.dump(report.to_dict(), f, indent=2, ensure_ascii=False)
        
#         print(f"\n✓ Audit report exported to: {output_path}")
    
#     def test_bench_mode(self, moe_file_path: str) -> Dict[str, Any]:
#         """
#         Test bench mode for organizations to test their draft MOE.
#         Returns preliminary compliance assessment without full audit.
#         """
#         print("\n" + "="*70)
#         print("TEST BENCH MODE - Draft MOE Compatibility Check")
#         print("="*70)
        
#         moe_text = self.moe_analyzer.load_moe(moe_file_path)
#         moe_structure = self.moe_analyzer.extract_structure(moe_text)
        
#         # Quick gap analysis (only critical requirements)
#         gaps = self.gap_analyzer.analyze_moe_against_requirements(
#             moe_structure,
#             requirement_type="article"  # Focus on hard law only
#         )
        
#         critical_gaps = [g for g in gaps if g.severity in ["critical", "major"]]
        
#         total_requirements = len(self.kg_builder.get_all_requirements(min_legal_weight=7))
#         compliance_score = ((total_requirements - len(critical_gaps)) / total_requirements * 100) if total_requirements > 0 else 0
        
#         result = {
#             "compliance_score": compliance_score,
#             "readiness_level": "ready" if compliance_score >= 90 else "needs_work" if compliance_score >= 70 else "not_ready",
#             "critical_gaps": [g.to_dict() for g in critical_gaps[:10]],
#             "recommendations": [
#                 "Address all critical gaps before submission",
#                 "Review sections with major gaps",
#                 "Ensure all mandatory procedures are documented"
#             ],
#             "estimated_approval_time": "2-3 weeks" if compliance_score >= 90 else "4-6 weeks" if compliance_score >= 70 else "8-12 weeks"
#         }
        
#         print(f"\n✓ Test Bench Analysis Complete")
#         print(f"  Compliance Score: {compliance_score:.1f}%")
#         print(f"  Readiness: {result['readiness_level']}")
#         print(f"  Critical Gaps: {len(critical_gaps)}")
        
#         return result


# # ==================== EXAMPLE USAGE ====================

# if __name__ == "__main__":
#     # Initialize the complete audit system
#     audit_system = AviationAuditSystem(
#         neo4j_uri=os.getenv("NEO4J_URI"),
#         neo4j_username=os.getenv("NEO4J_USERNAME"),
#         neo4j_password=os.getenv("NEO4J_PASSWORD"),
#         neo4j_database=os.getenv("NEO4J_DATABASE", "neo4j"),
#         model="gpt-oss:latest"
#     )
    
#     # WORKFLOW 1: Load regulation into Knowledge Graph
#     print("\n" + "="*70)
#     print("WORKFLOW 1: Building Legal Knowledge Graph")
#     print("="*70)
    
#     # First, you need to parse the regulation using the LegalDocumentHierarchyParser
#     # This should be done separately and saved as JSON
#     regulation_hierarchy_file = "easa_part145_hierarchy.json"
    
#     if os.path.exists(regulation_hierarchy_file):
#         audit_system.load_regulation_into_kg(regulation_hierarchy_file)
#     else:
#         print("⚠ Please first parse the EASA Part-145 regulation using LegalDocumentHierarchyParser")
#         print("  Example: parser.parse_document('easa_part145.txt')")
#         print("  Then: parser.export_for_neo4j('easa_part145_hierarchy.json')")
    
#     # WORKFLOW 2: Audit an organization's MOE
#     print("\n" + "="*70)
#     print("WORKFLOW 2: Auditing Organization MOE")
#     print("="*70)
    
#     moe_file = "organization_moe.txt"
    
#     if os.path.exists(moe_file):
#         audit_report = audit_system.audit_moe(
#             moe_file_path=moe_file,
#             organization_name="Example Aviation Maintenance Ltd",
#             regulation_version="EU 1321/2014 (2025 Amendment)",
#             moe_version="1.0"
#         )
        
#         # Export report
#         audit_system.export_report(audit_report, "audit_report.json")
        
#         # Display summary
#         print("\n" + audit_report.summary)
        
#         print("\n" + "="*70)
#         print("KEY RECOMMENDATIONS")
#         print("="*70)
        
#         for gap in audit_report.gaps[:5]:
#             print(f"\n[{gap.severity.upper()}] {gap.requirement_id}")
#             print(f"Gap: {gap.gap_description}")
#             print(f"Recommendations:")
#             for rec in gap.recommendations:
#                 print(f"  - {rec}")
        
#         print("\n" + "="*70)
#         print("AUDITOR VERIFICATION QUESTIONS (Sample)")
#         print("="*70)
        
#         for i, question in enumerate(audit_report.auditor_questions[:10], 1):
#             print(f"{i}. {question}")
    
#     else:
#         print("⚠ MOE file not found. Please provide organization MOE manual.")
    
#     # WORKFLOW 3: Test Bench Mode (for organizations)
#     print("\n" + "="*70)
#     print("WORKFLOW 3: Test Bench Mode")
#     print("="*70)
    
#     draft_moe_file = "draft_moe.txt"
    
#     if os.path.exists(draft_moe_file):
#         test_result = audit_system.test_bench_mode(draft_moe_file)
        
#         print("\n" + "="*70)
#         print("TEST BENCH RESULTS")
#         print("="*70)
#         print(f"Compliance Score: {test_result['compliance_score']:.1f}%")
#         print(f"Readiness Level: {test_result['readiness_level'].upper()}")
#         print(f"Estimated Approval Time: {test_result['estimated_approval_time']}")
        
#         print("\nTop Critical Issues:")
#         for gap in test_result['critical_gaps'][:5]:
#             print(f"  - {gap['gap_description'][:100]}...")
        
#         print("\nRecommendations:")
#         for rec in test_result['recommendations']:
#             print(f"  ✓ {rec}")
    
#     else:
#         print("⚠ No draft MOE provided for test bench mode.")
    
#     print("\n" + "="*70)
#     print("AUDIT SYSTEM DEMONSTRATION COMPLETE")
#     print("="*70)

