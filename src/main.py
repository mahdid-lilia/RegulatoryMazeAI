"""
Main Integration Script for Aviation Audit AI System
=====================================================

This script orchestrates the complete workflow:
1. Parse EASA regulations → Legal KG
2. Ingest MOE manuals → Structured data
3. Perform gap analysis → Compliance report
4. Generate audit questions → Support auditors

Usage:
    python main.py --mode [parse|audit|testbench|full]
"""

import os
import sys
import argparse
from pathlib import Path
from dotenv import load_dotenv
import json
from datetime import datetime

# Import our custom modules
from legal_hierarchy_parser import LegalDocumentHierarchyParser
from aviation_audit_system import AviationAuditSystem

load_dotenv()


class AuditWorkflowOrchestrator:
    """
    Orchestrates the complete audit workflow from regulation parsing to report generation.
    """
    
    def __init__(self):
        self.data_dir = Path("data")
        self.output_dir = Path("outputs")
        self.ensure_directories()
        
        print("\n" + "="*80)
        print("AVIATION AUDIT AI SYSTEM - TRAFICOM CHALLENGE")
        print("="*80)
        print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*80 + "\n")
    
    def ensure_directories(self):
        """Create necessary directory structure."""
        directories = [
            self.data_dir / "regulations",
            self.data_dir / "moe_manuals",
            self.output_dir / "reports",
            self.output_dir / "kg_exports",
            self.output_dir / "logs"
        ]
        
        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)
    
    def parse_regulation(self, regulation_file: str, output_name: str = None):
        """
        Parse EASA regulation and prepare for KG loading.
        
        Args:
            regulation_file: Path to regulation text file
            output_name: Optional custom output name
        """
        print("\n" + "🔧 PHASE 1: PARSING REGULATION")
        print("="*80)
        
        if not os.path.exists(regulation_file):
            print(f"❌ Error: Regulation file not found: {regulation_file}")
            print("\n💡 Please download EASA Part-145 from:")
            print("   https://www.easa.europa.eu/en/document-library/easy-access-rules")
            return None
        
        # Initialize parser
        parser = LegalDocumentHierarchyParser(
            model=os.getenv("OLLAMA_MODEL", "gpt-oss:latest")
          
        )
        
        try:
            # Parse document
            hierarchy = parser.parse_document(regulation_file)
            
            # Generate output filename
            if output_name is None:
                output_name = f"regulation_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            
            # Export for Neo4j
            kg_export_path = self.output_dir / "kg_exports" / f"{output_name}_hierarchy.json"
            parser.export_for_neo4j(str(kg_export_path))
            
            # Also export human-readable version
            readable_path = self.output_dir / "kg_exports" / f"{output_name}_readable.json"
            parser.export_to_json(str(readable_path))
            
            print(f"\n✅ Regulation parsed successfully!")
            print(f"   KG Export: {kg_export_path}")
            print(f"   Readable: {readable_path}")
            
            # Print statistics
            stats = hierarchy['statistics']
            print(f"\n📊 Statistics:")
            print(f"   Total Nodes: {stats['total_nodes']}")
            print(f"   Average Legal Weight: {stats['avg_weight_score']:.1f}/10")
            print(f"   Node Types: {', '.join(f'{k}: {v}' for k, v in stats['node_types'].items())}")
            
            return str(kg_export_path)
            
        except Exception as e:
            print(f"❌ Error parsing regulation: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def load_kg(self, hierarchy_file: str):
        """
        Load parsed regulation hierarchy into Neo4j Knowledge Graph.
        
        Args:
            hierarchy_file: Path to hierarchy JSON file
        """
        print("\n" + "🔧 PHASE 2: LOADING KNOWLEDGE GRAPH")
        print("="*80)
        
        if not os.path.exists(hierarchy_file):
            print(f"❌ Error: Hierarchy file not found: {hierarchy_file}")
            return False
        
        try:
            # Initialize audit system
            audit_system = AviationAuditSystem(
                neo4j_uri=os.getenv("NEO4J_URI"),
                neo4j_username=os.getenv("NEO4J_USERNAME"),
                neo4j_password=os.getenv("NEO4J_PASSWORD"),
                neo4j_database=os.getenv("NEO4J_DATABASE", "neo4j"),
                model=os.getenv("OLLAMA_MODEL", "gpt-oss:latest")
            )
            
            # Load regulation into KG
            audit_system.load_regulation_into_kg(hierarchy_file)
            
            print(f"\n✅ Knowledge Graph loaded successfully!")
            
            # Test query
            print("\n🔍 Testing KG with sample query...")
            requirements = audit_system.kg_builder.get_all_requirements(min_legal_weight=7)
            print(f"   Found {len(requirements)} high-priority requirements in KG")
            
            return audit_system
            
        except Exception as e:
            print(f"❌ Error loading KG: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def perform_audit(
        self,
        audit_system: AviationAuditSystem,
        moe_file: str,
        organization_name: str = None,
        regulation_version: str = "EU 1321/2014 (2025)",
        moe_version: str = "1.0"
    ):
        """
        Perform complete audit of MOE manual.
        
        Args:
            audit_system: Initialized AviationAuditSystem
            moe_file: Path to MOE manual
            organization_name: Name of organization (extracted if None)
            regulation_version: Version of regulation
            moe_version: Version of MOE
        """
        print("\n" + "🔧 PHASE 3: PERFORMING AUDIT")
        print("="*80)
        
        if not os.path.exists(moe_file):
            print(f"❌ Error: MOE file not found: {moe_file}")
            print("\n💡 Please provide organization MOE manual in:")
            print(f"   {self.data_dir / 'moe_manuals'}")
            return None
        
        try:
            # Extract organization name if not provided
            if organization_name is None:
                organization_name = Path(moe_file).stem.replace('_', ' ').title()
            
            # Perform audit
            audit_report = audit_system.audit_moe(
                moe_file_path=moe_file,
                organization_name=organization_name,
                regulation_version=regulation_version,
                moe_version=moe_version
            )
            
            # Generate output filename
            safe_org_name = organization_name.lower().replace(' ', '_')
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            report_path = self.output_dir / "reports" / f"audit_{safe_org_name}_{timestamp}.json"
            
            # Export report
            audit_system.export_report(audit_report, str(report_path))
            
            # Generate HTML summary
            html_path = self.output_dir / "reports" / f"audit_{safe_org_name}_{timestamp}.html"
            self._generate_html_report(audit_report, html_path)
            
            print(f"\n✅ Audit completed successfully!")
            print(f"   JSON Report: {report_path}")
            print(f"   HTML Report: {html_path}")
            
            # Print executive summary
            self._print_audit_summary(audit_report)
            
            return audit_report
            
        except Exception as e:
            print(f"❌ Error performing audit: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def test_bench(
        self,
        audit_system: AviationAuditSystem,
        draft_moe_file: str
    ):
        """
        Run test bench mode for draft MOE.
        
        Args:
            audit_system: Initialized AviationAuditSystem
            draft_moe_file: Path to draft MOE
        """
        print("\n" + "🔧 TEST BENCH MODE")
        print("="*80)
        
        if not os.path.exists(draft_moe_file):
            print(f"❌ Error: Draft MOE file not found: {draft_moe_file}")
            return None
        
        try:
            # Run test bench
            result = audit_system.test_bench_mode(draft_moe_file)
            
            # Save result
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            result_path = self.output_dir / "reports" / f"testbench_{timestamp}.json"
            
            with open(result_path, 'w') as f:
                json.dump(result, f, indent=2)
            
            print(f"\n✅ Test bench analysis completed!")
            print(f"   Result: {result_path}")
            
            # Print summary
            self._print_testbench_summary(result)
            
            return result
            
        except Exception as e:
            print(f"❌ Error in test bench: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _print_audit_summary(self, report):
        """Print executive summary of audit report."""
        print("\n" + "="*80)
        print("📊 EXECUTIVE SUMMARY")
        print("="*80)
        print(f"\nOrganization: {report.organization_name}")
        print(f"Audit Date: {report.audit_date}")
        print(f"Regulation: {report.regulation_version}")
        print(f"\n🎯 Overall Compliance: {report.overall_compliance_score:.1f}%")
        
        # Compliance gauge
        score = report.overall_compliance_score
        if score >= 90:
            status = "✅ EXCELLENT"
            color = "green"
        elif score >= 75:
            status = "⚠️ GOOD"
            color = "yellow"
        elif score >= 60:
            status = "⚠️ NEEDS IMPROVEMENT"
            color = "orange"
        else:
            status = "❌ CRITICAL"
            color = "red"
        
        print(f"Status: {status}")
        
        # Gap breakdown
        print(f"\n📋 Gap Analysis:")
        print(f"   Total Requirements: {report.total_requirements}")
        print(f"   Compliant: {report.compliant_count}")
        print(f"   Gaps Found: {len(report.gaps)}")
        
        severity_counts = {}
        for gap in report.gaps:
            severity_counts[gap.severity] = severity_counts.get(gap.severity, 0) + 1
        
        print(f"\n⚠️ Severity Breakdown:")
        for severity in ['critical', 'major', 'minor', 'observation']:
            count = severity_counts.get(severity, 0)
            icon = "🔴" if severity == 'critical' else "🟠" if severity == 'major' else "🟡" if severity == 'minor' else "🔵"
            print(f"   {icon} {severity.title()}: {count}")
        
        # Top gaps
        if report.gaps:
            print(f"\n🔍 Top Critical Issues:")
            critical_gaps = [g for g in report.gaps if g.severity == 'critical'][:3]
            for i, gap in enumerate(critical_gaps, 1):
                print(f"\n   {i}. {gap.requirement_id}")
                print(f"      {gap.gap_description[:100]}...")
                print(f"      Recommendations: {gap.recommendations[0] if gap.recommendations else 'See report'}")
        
        # Auditor questions
        print(f"\n❓ Verification Questions Generated: {len(report.auditor_questions)}")
        if report.auditor_questions:
            print(f"   Sample: {report.auditor_questions[0][:80]}...")
    
    def _print_testbench_summary(self, result):
        """Print test bench summary."""
        print("\n" + "="*80)
        print("📊 TEST BENCH RESULTS")
        print("="*80)
        
        score = result['compliance_score']
        readiness = result['readiness_level'].upper()
        
        # Status icon
        if readiness == "READY":
            status_icon = "✅"
        elif readiness == "NEEDS_WORK":
            status_icon = "⚠️"
        else:
            status_icon = "❌"
        
        print(f"\n{status_icon} Readiness Level: {readiness}")
        print(f"🎯 Compliance Score: {score:.1f}%")
        print(f"⏱️ Estimated Approval Time: {result['estimated_approval_time']}")
        
        print(f"\n🔍 Critical Issues Found: {len(result['critical_gaps'])}")
        if result['critical_gaps']:
            for i, gap in enumerate(result['critical_gaps'][:3], 1):
                print(f"   {i}. {gap['gap_description'][:80]}...")
        
        print(f"\n💡 Recommendations:")
        for rec in result['recommendations']:
            print(f"   ✓ {rec}")
    
    def _generate_html_report(self, report, output_path):
        """Generate HTML version of audit report."""
        html_content = f"""
<!DOCTYPE html>
<html>
<head>
    <title>Audit Report - {report.organization_name}</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 40px; background: #f5f5f5; }}
        .container {{ background: white; padding: 30px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
        h1 {{ color: #2c3e50; border-bottom: 3px solid #3498db; padding-bottom: 10px; }}
        h2 {{ color: #34495e; margin-top: 30px; }}
        .metric {{ display: inline-block; margin: 20px; padding: 20px; background: #ecf0f1; border-radius: 8px; }}
        .metric-value {{ font-size: 36px; font-weight: bold; color: #3498db; }}
        .metric-label {{ font-size: 14px; color: #7f8c8d; }}
        .gap {{ margin: 20px 0; padding: 15px; border-left: 4px solid #e74c3c; background: #fef5f5; }}
        .gap.major {{ border-color: #f39c12; background: #fef9f5; }}
        .gap.minor {{ border-color: #f1c40f; background: #fffef5; }}
        .gap.observation {{ border-color: #3498db; background: #f5f9fe; }}
        .severity {{ display: inline-block; padding: 4px 12px; border-radius: 4px; font-size: 12px; font-weight: bold; color: white; }}
        .severity.critical {{ background: #e74c3c; }}
        .severity.major {{ background: #f39c12; }}
        .severity.minor {{ background: #f1c40f; color: #333; }}
        .severity.observation {{ background: #3498db; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>Audit Report: {report.organization_name}</h1>
        
        <div style="color: #7f8c8d; margin-bottom: 20px;">
            <strong>Date:</strong> {report.audit_date} | 
            <strong>Regulation:</strong> {report.regulation_version} | 
            <strong>MOE Version:</strong> {report.moe_version}
        </div>
        
        <div>
            <div class="metric">
                <div class="metric-value">{report.overall_compliance_score:.1f}%</div>
                <div class="metric-label">Overall Compliance</div>
            </div>
            <div class="metric">
                <div class="metric-value">{len(report.gaps)}</div>
                <div class="metric-label">Gaps Found</div>
            </div>
            <div class="metric">
                <div class="metric-value">{report.compliant_count}/{report.total_requirements}</div>
                <div class="metric-label">Requirements Met</div>
            </div>
        </div>
        
        <h2>Executive Summary</h2>
        <div style="white-space: pre-wrap; background: #ecf0f1; padding: 15px; border-radius: 4px;">
{report.summary}
        </div>
        
        <h2>Compliance Gaps</h2>
"""
        
        for gap in report.gaps[:20]:  # Top 20 gaps
            html_content += f"""
        <div class="gap {gap.severity}">
            <div><span class="severity {gap.severity}">{gap.severity.upper()}</span></div>
            <h3>{gap.requirement_id}</h3>
            <p><strong>Requirement:</strong> {gap.requirement_text[:200]}...</p>
            <p><strong>Gap:</strong> {gap.gap_description}</p>
            <p><strong>MOE Section:</strong> {gap.moe_section or 'Not addressed'}</p>
            <p><strong>Recommendations:</strong></p>
            <ul>
                {"".join(f"<li>{rec}</li>" for rec in gap.recommendations)}
            </ul>
        </div>
"""
        
        html_content += """
    </div>
</body>
</html>
"""
        
        with open(output_path, 'w') as f:
            f.write(html_content)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Aviation Audit AI System - Traficom Challenge"
    )
    
    parser.add_argument(
        '--mode',
        choices=['parse', 'audit', 'testbench', 'full'],
        default='full',
        help='Operation mode: parse (regulation only), audit (MOE audit), testbench (draft check), full (complete workflow)'
    )
    
    parser.add_argument(
        '--regulation',
        type=str,
        default='data/regulations/easa_part145.txt',
        help='Path to regulation file'
    )
    
    parser.add_argument(
        '--moe',
        type=str,
        default='data/moe_manuals/organization_moe.txt',
        help='Path to MOE manual'
    )
    
    parser.add_argument(
        '--org-name',
        type=str,
        help='Organization name (optional)'
    )
    
    parser.add_argument(
        '--hierarchy',
        type=str,
        help='Path to pre-parsed regulation hierarchy JSON (skip parsing)'
    )
    
    args = parser.parse_args()
    
    # Initialize orchestrator
    orchestrator = AuditWorkflowOrchestrator()
    
    try:
        if args.mode in ['parse', 'full']:
            # Parse regulation
            hierarchy_file = orchestrator.parse_regulation(args.regulation, "easa_part145")
            
            if hierarchy_file is None:
                print("\n❌ Failed to parse regulation. Exiting.")
                sys.exit(1)
        
        else:
            # Use existing hierarchy
            hierarchy_file = args.hierarchy
            if not hierarchy_file:
                print("❌ Error: --hierarchy required for audit/testbench modes")
                sys.exit(1)
        
        if args.mode in ['audit', 'testbench', 'full']:
            # Load KG
            audit_system = orchestrator.load_kg(hierarchy_file)
            
            if audit_system is None:
                print("\n❌ Failed to load Knowledge Graph. Exiting.")
                sys.exit(1)
        
        if args.mode in ['audit', 'full']:
            # Perform audit
            report = orchestrator.perform_audit(
                audit_system,
                args.moe,
                args.org_name
            )
            
            if report is None:
                print("\n❌ Audit failed. Check logs.")
                sys.exit(1)
        
        if args.mode == 'testbench':
            # Test bench mode
            result = orchestrator.test_bench(audit_system, args.moe)
            
            if result is None:
                print("\n❌ Test bench failed. Check logs.")
                sys.exit(1)
        
        print("\n" + "="*80)
        print("✅ WORKFLOW COMPLETED SUCCESSFULLY")
        print("="*80)
        print(f"\nResults saved in: {orchestrator.output_dir}")
        print("\nNext steps:")
        print("  1. Review audit reports in outputs/reports/")
        print("  2. Share with auditors for verification")
        print("  3. Present at Slush! 🚀")
        print("="*80 + "\n")
        
    except KeyboardInterrupt:
        print("\n\n⚠️ Operation cancelled by user.")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()