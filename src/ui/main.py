import streamlit as st
import os
import json
import pandas as pd
from pathlib import Path
import sys
from typing import Dict, List
import tempfile
from datetime import datetime
import plotly.graph_objects as go


# Import your classes (adjust paths as needed)
from file_convertor import FileConvertor
from rag_agent import Neo4jKnowledgeGraphRAG

# Page configuration
st.set_page_config(
    page_title="Neo4j Compliance Analyzer",
    page_icon="🔍",
    layout="wide"
)

# Initialize session state
if 'neo4j_connected' not in st.session_state:
    st.session_state.neo4j_connected = False
if 'rag_instance' not in st.session_state:
    st.session_state.rag_instance = None
if 'converted_files' not in st.session_state:
    st.session_state.converted_files = []
if 'analysis_results' not in st.session_state:
    st.session_state.analysis_results = None
if 'schema_stats' not in st.session_state:
    st.session_state.schema_stats = None

# Connection storage file
CONNECTION_FILE = "neo4j_connections.csv"
CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "neo4j_compliance_app")
CONVERTED_FILES_DIR = os.path.join(CACHE_DIR, "converted_files")
UPLOADS_DIR = os.path.join(CACHE_DIR, "uploads")

# Create cache directories
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(CONVERTED_FILES_DIR, exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)

def load_saved_connections():
    """Load saved Neo4j connections from CSV"""
    if os.path.exists(CONNECTION_FILE):
        try:
            df = pd.read_csv(CONNECTION_FILE)
            return df.to_dict('records')
        except:
            return []
    return []

def save_connection(uri, username, password, database, connection_name):
    """Save Neo4j connection to CSV"""
    connections = load_saved_connections()
    
    # Check if connection name exists, update or add
    found = False
    for conn in connections:
        if conn['name'] == connection_name:
            conn['uri'] = uri
            conn['username'] = username
            conn['password'] = password
            conn['database'] = database
            conn['last_used'] = datetime.now().isoformat()
            found = True
            break
    
    if not found:
        connections.append({
            'name': connection_name,
            'uri': uri,
            'username': username,
            'password': password,
            'database': database,
            'last_used': datetime.now().isoformat()
        })
    
    df = pd.DataFrame(connections)
    df.to_csv(CONNECTION_FILE, index=False)

def connect_to_neo4j(uri, username, password, database, llm_model, llm_provider):
    """Initialize Neo4j connection"""
    try:
        rag = Neo4jKnowledgeGraphRAG(
            neo4j_uri=uri,
            neo4j_username=username,
            neo4j_password=password,
            neo4j_database=database,
            llm_model=llm_model,
            llm_provider=llm_provider
        )
        
        if rag.test_connection():
            st.session_state.rag_instance = rag
            st.session_state.neo4j_connected = True
            # Load schema statistics
            load_schema_stats()
            return True, "✅ Connected successfully!"
        else:
            return False, "❌ Connection test failed"
    except Exception as e:
        return False, f"❌ Error: {str(e)}"

def load_schema_stats():
    """Load and cache schema statistics"""
    if not st.session_state.rag_instance:
        pass
    
    try:
        # Get node labels and counts
        node_query = """
        CALL db.labels() YIELD label
        CALL apoc.cypher.run('MATCH (n:`' + label + '`) RETURN count(n) as count', {})
        YIELD value
        RETURN label, value.count as count
        ORDER BY count DESC
        """
        
        # Get relationship types and counts
        rel_query = """
        CALL db.relationshipTypes() YIELD relationshipType
        CALL apoc.cypher.run('MATCH ()-[r:`' + relationshipType + '`]->() RETURN count(r) as count', {})
        YIELD value
        RETURN relationshipType, value.count as count
        ORDER BY count DESC
        """
        
        # Get relationship patterns (source -> relationship -> target)
        pattern_query = """
        MATCH (source)-[r]->(target)
        WITH labels(source)[0] as sourceLabel, type(r) as relType, labels(target)[0] as targetLabel, count(*) as count
        RETURN sourceLabel, relType, targetLabel, count
        ORDER BY count DESC
        LIMIT 50
        """
        
        nodes_data = st.session_state.rag_instance.graph.query(node_query)
        rels_data = st.session_state.rag_instance.graph.query(rel_query)
        patterns_data = st.session_state.rag_instance.graph.query(pattern_query)
        
        st.session_state.schema_stats = {
            'nodes': nodes_data,
            'relationships': rels_data,
            'patterns': patterns_data,
            'total_nodes': sum([n['count'] for n in nodes_data]),
            'total_relationships': sum([r['count'] for r in rels_data])
        }
        
    except Exception as e:
        st.session_state.schema_stats = None
        print(f"Error loading schema stats: {e}")

# Main UI
st.title("🔍 Neo4j Compliance Analyzer")
st.markdown("---")

# Create two columns
left_col, right_col = st.columns([1, 2])

# ========== LEFT COLUMN ==========
with left_col:
    st.header("⚙️ Configuration")
    
    # Neo4j Connection Section
    st.subheader("1. Neo4j Connection")
    
    # Load saved connections
    saved_connections = load_saved_connections()
    connection_names = ["New Connection"] + [conn['name'] for conn in saved_connections]
    
    selected_connection = st.selectbox(
        "Select Connection",
        connection_names,
        key="connection_select"
    )
    
    # Pre-fill if existing connection selected
    if selected_connection != "New Connection":
        conn_data = next((c for c in saved_connections if c['name'] == selected_connection), None)
        default_uri = conn_data['uri'] if conn_data else ""
        default_username = conn_data['username'] if conn_data else ""
        default_password = conn_data['password'] if conn_data else ""
        default_database = conn_data['database'] if conn_data else "neo4j"
    else:
        default_uri = ""
        default_username = ""
        default_password = ""
        default_database = "neo4j"
    
    with st.form("neo4j_connection_form"):
        connection_name = st.text_input("Connection Name", value=selected_connection if selected_connection != "New Connection" else "")
        neo4j_uri = st.text_input("Neo4j URI", value=default_uri, placeholder="neo4j+s://xxxxx.databases.neo4j.io")
        neo4j_username = st.text_input("Username", value=default_username, placeholder="neo4j")
        neo4j_password = st.text_input("Password", value=default_password, type="password")
        neo4j_database = st.text_input("Database", value=default_database, placeholder="neo4j")
        
        st.markdown("**LLM Configuration**")
        llm_provider = st.selectbox("LLM Provider", ["ollama", "openai"], index=0)
        llm_model = st.text_input("LLM Model", value="qwen3-embedding:8b")
        
        col1, col2 = st.columns(2)
        with col1:
            connect_button = st.form_submit_button("🔌 Connect", use_container_width=True)
        with col2:
            save_button = st.form_submit_button("💾 Save", use_container_width=True)
        
        if connect_button:
            if not all([neo4j_uri, neo4j_username, neo4j_password, neo4j_database]):
                st.error("Please fill all connection fields")
            else:
                with st.spinner("Connecting to Neo4j..."):
                    success, message = connect_to_neo4j(
                        neo4j_uri, neo4j_username, neo4j_password, 
                        neo4j_database, llm_model, llm_provider
                    )
                    if success:
                        st.success(message)
                        st.rerun()
                    else:
                        st.error(message)
        
        if save_button:
            if not all([connection_name, neo4j_uri, neo4j_username, neo4j_password, neo4j_database]):
                st.error("Please fill all fields before saving")
            else:
                save_connection(neo4j_uri, neo4j_username, neo4j_password, neo4j_database, connection_name)
                st.success(f"✅ Connection '{connection_name}' saved!")
                st.rerun()
    
    # Connection status
    if st.session_state.neo4j_connected:
        st.success("🟢 Connected to Neo4j")
        if st.button("Disconnect"):
            st.session_state.neo4j_connected = False
            st.session_state.rag_instance = None
            st.rerun()
    else:
        st.warning("🔴 Not connected")
    
    st.markdown("---")
    
    # File Upload Section
    st.subheader("2. Upload File")
    
    extraction_method = st.radio(
        "Extraction Method",
        ["Nougat OCR (Advanced)", "PyPDF/Tesseract (Basic)"],
        help="Choose extraction method. Nougat requires installation: pip install nougat-ocr"
    )
    
    uploaded_file = st.file_uploader(
        "Choose a file to convert",
        type=['pdf', 'png', 'jpg', 'jpeg', 'tiff', 'bmp', 'txt'],
        help="Upload a PDF, image, or text file for processing"
    )
    
    if uploaded_file is not None:
        # Save uploaded file temporarily
        temp_dir = tempfile.gettempdir()
        input_path = os.path.join(temp_dir, uploaded_file.name)
        
        with open(input_path, 'wb') as f:
            f.write(uploaded_file.getbuffer())
        
        st.info(f"📄 Uploaded: {uploaded_file.name}")
        
        if st.button("🔄 Convert to Text", use_container_width=True):
            output_container = st.empty()
            progress_bar = st.progress(0)
            
            with st.spinner("Converting file..."):
                try:
                    basename = os.path.splitext(os.path.basename(uploaded_file.name))[0]
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    output_filename = f"{timestamp}_{basename}.txt"
                    output_file = os.path.join(CONVERTED_FILES_DIR, output_filename)
                    
                    progress_bar.progress(30)
                    output_container.info("🔄 Running text extraction...")
                    
                    # Handle .txt files directly
                    if input_path.endswith('.txt'):
                        import shutil
                        shutil.copy(input_path, output_file)
                        progress_bar.progress(100)
                        converted_file = output_file
                    
                    # Use basic extraction method
                    elif extraction_method == "PyPDF/Tesseract (Basic)":
                        text_content = ""
                        
                        # Extract from PDF
                        if input_path.endswith('.pdf'):
                            try:
                                import PyPDF2
                                with open(input_path, 'rb') as file:
                                    pdf_reader = PyPDF2.PdfReader(file)
                                    for page_num in range(len(pdf_reader.pages)):
                                        page = pdf_reader.pages[page_num]
                                        text_content += page.extract_text() + "\n"
                                progress_bar.progress(70)
                            except ImportError:
                                st.error("PyPDF2 not installed. Run: pip install PyPDF2")
                                
                        
                        # Extract from images using Tesseract
                        else:
                            try:
                                from PIL import Image
                                import pytesseract
                                
                                img = Image.open(input_path)
                                text_content = pytesseract.image_to_string(img)
                                progress_bar.progress(70)
                            except ImportError as ie:
                                st.error(f"Missing library: {ie}. Install: pip install Pillow pytesseract")
                                
                            except Exception as e:
                                st.error(f"Tesseract error: {e}. Ensure Tesseract is installed on your system.")
                                
                        
                        # Save extracted text
                        with open(output_file, 'w', encoding='utf-8') as f:
                            f.write(text_content)
                        
                        converted_file = output_file
                        progress_bar.progress(100)
                    
                    # Use Nougat method
                    else:
                        convertor = FileConvertor()
                        
                        # Create temporary output directory for Nougat
                        nougat_output_dir = os.path.join(CONVERTED_FILES_DIR, f"nougat_temp_{timestamp}")
                        os.makedirs(nougat_output_dir, exist_ok=True)
                        
                        # Capture output
                        import io
                        import contextlib
                        
                        f = io.StringIO()
                        with contextlib.redirect_stdout(f):
                            convertor.extract_text(input_path, nougat_output_dir)
                        
                        output_text = f.getvalue()
                        progress_bar.progress(70)
                        
                        # Find converted file - check multiple possible locations
                        converted_file = None
                        
                        # Possible output locations
                        possible_files = [
                            os.path.join(nougat_output_dir, f"text_{basename}.mmd"),
                            os.path.join(nougat_output_dir, f"{basename}.mmd"),
                            os.path.join(nougat_output_dir, f"text_{basename}", f"{basename}.mmd"),
                        ]
                        
                        # Also search in nougat_output_dir directory
                        if os.path.exists(nougat_output_dir):
                            for root, dirs, files in os.walk(nougat_output_dir):
                                for file in files:
                                    if file.endswith('.mmd'):
                                        possible_files.append(os.path.join(root, file))
                        
                        for file_path in possible_files:
                            if os.path.exists(file_path):
                                # Copy to final location with .txt extension
                                with open(file_path, 'r', encoding='utf-8') as src:
                                    content = src.read()
                                with open(output_file, 'w', encoding='utf-8') as dst:
                                    dst.write(content)
                                converted_file = output_file
                                break
                        
                        # Clean up temporary Nougat directory
                        if os.path.exists(nougat_output_dir):
                            import shutil
                            shutil.rmtree(nougat_output_dir)
                        
                        progress_bar.progress(100)
                        
                        if not converted_file:
                            output_container.error("❌ Conversion failed - no output file found")
                            with st.expander("🔍 Debug Information"):
                                st.write("**Output directory:**", nougat_output_dir)
                                st.write("**Expected basename:**", basename)
                                st.write("**Searched locations:**")
                                for pf in possible_files:
                                    st.write(f"  - {pf} {'✓' if os.path.exists(pf) else '✗'}")
                                
                                st.write("**Conversion output:**")
                                st.code(output_text)
                            
                    
                    # Success - file found
                    if converted_file and os.path.exists(converted_file):
                        # Add to session state with metadata
                        file_metadata = {
                            'path': converted_file,
                            'original_name': uploaded_file.name,
                            'timestamp': timestamp,
                            'size': os.path.getsize(converted_file)
                        }
                        st.session_state.converted_files.append(file_metadata)
                        
                        output_container.success(f"✅ Converted successfully!")
                        st.info(f"📝 Output: {os.path.basename(converted_file)}")
                        st.caption(f"💾 Saved to: {converted_file}")
                        
                        # Show file preview
                        with st.expander("📄 Preview converted text"):
                            with open(converted_file, 'r', encoding='utf-8') as f:
                                content = f.read()
                                st.text_area("", content[:1000] + "..." if len(content) > 1000 else content, 
                                           height=200, disabled=True)
                                st.caption(f"File size: {len(content)} characters")
                    else:
                        output_container.error("❌ File not created properly")
                        
                except Exception as e:
                    progress_bar.empty()
                    output_container.error(f"❌ Error: {str(e)}")
                    with st.expander("🐛 Full Error Details"):
                        import traceback
                        st.code(traceback.format_exc())
    
    # Analysis Configuration
    st.subheader("3. Analysis Settings")
    
    if st.session_state.converted_files:
        # Display converted files with more info
        file_options = [f"{f['original_name']} ({f['timestamp']})" for f in st.session_state.converted_files]
        selected_idx = st.selectbox(
            "Select converted file",
            range(len(file_options)),
            format_func=lambda x: file_options[x]
        )
        selected_file = st.session_state.converted_files[selected_idx]['path']
        
        # Show file info
        file_info = st.session_state.converted_files[selected_idx]
        st.caption(f"📁 {os.path.basename(file_info['path'])}")
        st.caption(f"📊 Size: {file_info['size']:,} bytes")
    else:
        st.warning("No converted files available")
        selected_file = None
    
    # Cache management
    with st.expander("🗂️ Cache Management"):
        st.write(f"**Cache Location:** `{CACHE_DIR}`")
        
        # Count files
        uploaded_count = len([f for f in os.listdir(UPLOADS_DIR)]) if os.path.exists(UPLOADS_DIR) else 0
        converted_count = len([f for f in os.listdir(CONVERTED_FILES_DIR)]) if os.path.exists(CONVERTED_FILES_DIR) else 0
        
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Uploaded Files", uploaded_count)
        with col2:
            st.metric("Converted Files", converted_count)
        
        if st.button("🗑️ Clear All Cache", type="secondary"):
            try:
                import shutil
                if os.path.exists(UPLOADS_DIR):
                    shutil.rmtree(UPLOADS_DIR)
                if os.path.exists(CONVERTED_FILES_DIR):
                    shutil.rmtree(CONVERTED_FILES_DIR)
                os.makedirs(UPLOADS_DIR, exist_ok=True)
                os.makedirs(CONVERTED_FILES_DIR, exist_ok=True)
                st.session_state.converted_files = []
                st.success("✅ Cache cleared!")
                st.rerun()
            except Exception as e:
                st.error(f"Error clearing cache: {e}")
    
    st.markdown("---")
    
    embedding_provider = st.selectbox("Embedding Provider", ["ollama", "openai"])
    embedding_model = st.text_input("Embedding Model", value="qwen3-embedding:8b")
    gap_threshold = st.slider("Gap Threshold", 0.0, 1.0, 0.9, 0.05, 
                             help="Similarity threshold: scores above this are considered gaps")
    
    if st.button("🔍 Run Analysis", use_container_width=True, disabled=not (st.session_state.neo4j_connected and selected_file)):
        if not st.session_state.neo4j_connected:
            st.error("Please connect to Neo4j first")
        elif not selected_file:
            st.error("Please convert a file first")
        else:
            with st.spinner("Analyzing compliance gaps..."):
                try:
                    t2c_llm = {"type": embedding_provider, "model_name": embedding_model}
                    results = st.session_state.rag_instance.analyze_moe_file(
                        moe_file_path=selected_file,
                        t2c_llm=t2c_llm,
                        gap_threshold=gap_threshold
                    )
                    st.session_state.analysis_results = results
                    st.success("✅ Analysis complete!")
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ Analysis error: {str(e)}")

# ========== RIGHT COLUMN ==========
with right_col:
    st.header("📊 Results")
    
    if st.session_state.analysis_results:
        results = st.session_state.analysis_results
        
        # Summary metrics
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Total Chunks", results['total_chunks'])
        with col2:
            st.metric("Gaps Found", len(results['gaps']))
        with col3:
            st.metric("Gap %", f"{results['gap_percentage']:.1f}%")
        
        st.markdown("---")
        
        # Tabs for different views
        tab1, tab2, tab3 = st.tabs(["🔴 Compliance Gaps", "✅ Compliant", "📈 Statistics"])
        
        with tab1:
            st.subheader("Top Compliance Gaps (Lowest Similarity)")
            
            if results['gaps']:
                for i, gap in enumerate(results['gaps'][:20], 1):
                    with st.expander(f"Gap #{i} - Similarity: {gap['similarity_score']:.3f} - {gap['chunk_id']}"):
                        st.markdown(f"**Section:** {gap['section']}")
                        st.markdown(f"**Similarity Score:** {gap['similarity_score']:.3f}")
                        
                        st.markdown("**MOE Text:**")
                        st.text_area("", gap['full_text'], height=150, key=f"gap_text_{i}", disabled=True)
                        
                        if gap['closest_requirement']:
                            st.markdown("**Closest Requirement:**")
                            req_text = gap['closest_requirement']['properties'].get('content', 'N/A')
                            st.text_area("", req_text[:500] + "..." if len(req_text) > 500 else req_text, 
                                       height=100, key=f"req_text_{i}", disabled=True)
                        else:
                            st.warning("⚠️ NO MATCHING REQUIREMENT FOUND")
            else:
                st.success("No gaps found! All content is compliant.")
        
        with tab2:
            st.subheader("Compliant Chunks")
            
            if results['compliant']:
                for i, comp in enumerate(results['compliant'][:10], 1):
                    with st.expander(f"Compliant #{i} - Similarity: {comp['similarity_score']:.3f}"):
                        st.markdown(f"**Section:** {comp['section']}")
                        st.markdown(f"**Similarity Score:** {comp['similarity_score']:.3f}")
                        st.text_area("", comp['full_text'], height=100, key=f"comp_text_{i}", disabled=True)
            else:
                st.info("No compliant chunks found.")
        
        with tab3:
            st.subheader("Analysis Statistics")
            
            # Distribution chart
            
            fig = go.Figure(data=[
                go.Bar(name='Gaps', x=['Gaps'], y=[len(results['gaps'])], marker_color='red'),
                go.Bar(name='Compliant', x=['Compliant'], y=[len(results['compliant'])], marker_color='green')
            ])
            fig.update_layout(title="Compliance Distribution", yaxis_title="Number of Chunks")
            st.plotly_chart(fig, use_container_width=True)
            
            # Similarity score distribution
            gap_scores = [g['similarity_score'] for g in results['gaps']]
            comp_scores = [c['similarity_score'] for c in results['compliant']]
            
            fig2 = go.Figure()
            fig2.add_trace(go.Histogram(x=gap_scores, name='Gaps', marker_color='red', opacity=0.7))
            fig2.add_trace(go.Histogram(x=comp_scores, name='Compliant', marker_color='green', opacity=0.7))
            fig2.update_layout(
                title="Similarity Score Distribution",
                xaxis_title="Similarity Score",
                yaxis_title="Count",
                barmode='overlay'
            )
            st.plotly_chart(fig2, use_container_width=True)
            
            # Export results
            st.markdown("---")
            st.subheader("Export Results")
            
            # Convert to DataFrame
            gaps_df = pd.DataFrame([
                {
                    'chunk_id': g['chunk_id'],
                    'section': g['section'],
                    'similarity_score': g['similarity_score'],
                    'chunk_text': g['full_text']
                } for g in results['gaps']
            ])
            
            csv = gaps_df.to_csv(index=False, quoting=1, escapechar="\\")
            st.download_button(
                "📥 Download Gaps as CSV",
                csv,
                "compliance_gaps.csv",
                "text/csv",
                use_container_width=True
            )
    
    else:
        st.info("👈 Upload a file and run analysis to see results")
        
        # Show schema visualization if connected
        if st.session_state.neo4j_connected and st.session_state.schema_stats:
            st.subheader("📊 Database Schema Visualization")
            
            stats = st.session_state.schema_stats
            
            # Overview metrics
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("Total Nodes", f"{stats['total_nodes']:,}")
            with col2:
                st.metric("Total Relationships", f"{stats['total_relationships']:,}")
            with col3:
                node_types = len(stats['nodes'])
                rel_types = len(stats['relationships'])
                st.metric("Node/Rel Types", f"{node_types}/{rel_types}")
            
            st.markdown("---")
            
            # Tabs for different visualizations
            schema_tab1, schema_tab2, schema_tab3 = st.tabs(["📍 Node Labels", "🔗 Relationships", "🌐 Graph Patterns"])
            
            with schema_tab1:
                st.subheader("Node Distribution by Label")
                
                if stats['nodes']:
                    # Create DataFrame
                    nodes_df = pd.DataFrame(stats['nodes'])
                    
                    # Bar chart
                    import plotly.express as px
                    fig = px.bar(
                        nodes_df,
                        x='label',
                        y='count',
                        title='Node Count by Label',
                        labels={'label': 'Node Label', 'count': 'Count'},
                        color='count',
                        color_continuous_scale='Blues'
                    )
                    fig.update_layout(showlegend=False, xaxis_tickangle=-45)
                    st.plotly_chart(fig, use_container_width=True)
                    
                    # Pie chart
                    fig2 = px.pie(
                        nodes_df,
                        values='count',
                        names='label',
                        title='Node Distribution'
                    )
                    st.plotly_chart(fig2, use_container_width=True)
                    
                    # Data table
                    st.dataframe(
                        nodes_df.style.background_gradient(cmap='Blues', subset=['count']),
                        use_container_width=True
                    )
                    
                    # Download button
                    csv = nodes_df.to_csv(index=False)
                    st.download_button(
                        "📥 Download Node Statistics",
                        csv,
                        "node_statistics.csv",
                        "text/csv"
                    )
                else:
                    st.info("No node labels found in the database.")
            
            with schema_tab2:
                st.subheader("Relationship Type Distribution")
                
                if stats['relationships']:
                    # Create DataFrame
                    rels_df = pd.DataFrame(stats['relationships'])
                    
                    # Bar chart
                    fig = px.bar(
                        rels_df,
                        x='relationshipType',
                        y='count',
                        title='Relationship Count by Type',
                        labels={'relationshipType': 'Relationship Type', 'count': 'Count'},
                        color='count',
                        color_continuous_scale='Greens'
                    )
                    fig.update_layout(showlegend=False, xaxis_tickangle=-45)
                    st.plotly_chart(fig, use_container_width=True)
                    
                    # Horizontal bar for better readability if many types
                    if len(rels_df) > 5:
                        fig3 = px.bar(
                            rels_df,
                            y='relationshipType',
                            x='count',
                            title='Relationship Types (Horizontal)',
                            labels={'relationshipType': 'Relationship Type', 'count': 'Count'},
                            orientation='h',
                            color='count',
                            color_continuous_scale='Greens'
                        )
                        st.plotly_chart(fig3, use_container_width=True)
                    
                    # Data table
                    st.dataframe(
                        rels_df.style.background_gradient(cmap='Greens', subset=['count']),
                        use_container_width=True
                    )
                    
                    # Download button
                    csv = rels_df.to_csv(index=False)
                    st.download_button(
                        "📥 Download Relationship Statistics",
                        csv,
                        "relationship_statistics.csv",
                        "text/csv"
                    )
                else:
                    st.info("No relationships found in the database.")
            
            with schema_tab3:
                st.subheader("Graph Patterns Analysis")
                
                if stats['patterns']:
                    # Create DataFrame
                    patterns_df = pd.DataFrame(stats['patterns'])
                    patterns_df['pattern'] = patterns_df.apply(
                        lambda x: f"({x['sourceLabel']})-[{x['relType']}]->({x['targetLabel']})",
                        axis=1
                    )
                    
                    # Top patterns bar chart
                    fig = px.bar(
                        patterns_df.head(20),
                        x='pattern',
                        y='count',
                        title='Top 20 Graph Patterns',
                        labels={'pattern': 'Pattern', 'count': 'Count'},
                        color='count',
                        color_continuous_scale='Purples'
                    )
                    fig.update_layout(showlegend=False, xaxis_tickangle=-45, height=500)
                    st.plotly_chart(fig, use_container_width=True)
                    
                    # Sunburst chart for hierarchical view
                    import plotly.graph_objects as go
                    
                    # Create hierarchical structure
                    sunburst_data = []
                    for _, row in patterns_df.iterrows():
                        sunburst_data.append({
                            'labels': row['sourceLabel'],
                            'parents': '',
                            'values': row['count']
                        })
                        sunburst_data.append({
                            'labels': f"{row['sourceLabel']}-{row['relType']}",
                            'parents': row['sourceLabel'],
                            'values': row['count']
                        })
                        sunburst_data.append({
                            'labels': row['targetLabel'],
                            'parents': f"{row['sourceLabel']}-{row['relType']}",
                            'values': row['count']
                        })
                    
                    # Aggregate duplicates
                    from collections import defaultdict
                    aggregated = defaultdict(lambda: {'parents': '', 'values': 0})
                    for item in sunburst_data:
                        key = item['labels']
                        if aggregated[key]['parents'] == '':
                            aggregated[key]['parents'] = item['parents']
                        aggregated[key]['values'] += item['values']
                    
                    labels = list(aggregated.keys())
                    parents = [aggregated[k]['parents'] for k in labels]
                    values = [aggregated[k]['values'] for k in labels]
                    
                    fig2 = go.Figure(go.Sunburst(
                        labels=labels,
                        parents=parents,
                        values=values,
                        branchvalues="total"
                    ))
                    fig2.update_layout(title="Graph Pattern Hierarchy", height=600)
                    st.plotly_chart(fig2, use_container_width=True)
                    
                    # Detailed patterns table
                    st.markdown("#### Detailed Pattern Breakdown")
                    
                    # Group by source label
                    for source in patterns_df['sourceLabel'].unique():
                        with st.expander(f"📌 {source} Node Patterns"):
                            source_patterns = patterns_df[patterns_df['sourceLabel'] == source]
                            
                            # Create formatted display
                            for _, row in source_patterns.iterrows():
                                col1, col2, col3, col4 = st.columns([2, 2, 2, 1])
                                with col1:
                                    st.write(f"**{row['sourceLabel']}**")
                                with col2:
                                    st.write(f"→ *{row['relType']}* →")
                                with col3:
                                    st.write(f"**{row['targetLabel']}**")
                                with col4:
                                    st.metric("", row['count'])
                    
                    # Download button
                    csv = patterns_df.to_csv(index=False)
                    st.download_button(
                        "📥 Download Pattern Statistics",
                        csv,
                        "pattern_statistics.csv",
                        "text/csv"
                    )
                else:
                    st.info("No graph patterns found in the database.")
            
            # Refresh button
            st.markdown("---")
            if st.button("🔄 Refresh Schema Statistics"):
                with st.spinner("Loading schema data..."):
                    load_schema_stats()
                    st.success("✅ Schema statistics refreshed!")
                    st.rerun()
        
        elif st.session_state.neo4j_connected:
            st.info("Loading schema statistics...")
            with st.spinner("Analyzing database schema..."):
                load_schema_stats()
                st.rerun()

# Footer
st.markdown("---")
st.markdown(
    "<div style='text-align: center; color: gray;'>"
    "Neo4j Compliance Analyzer | Built with Streamlit"
    "</div>",
    unsafe_allow_html=True
)