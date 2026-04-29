import streamlit as st
import os
import pandas as pd
import json
from dotenv import load_dotenv
from src.search_engine import (
    SearchManager, SemanticScholarSource, ArXivSource, 
    LensSource, CrossrefSource, GoogleScholarSource, 
    WebOfScienceSource, ScopusSource
)
from src.utils import is_duplicate, update_prisma_metrics, calculate_relevance
from src.storage import load_json, save_json
from src.llm_utils import get_refined_query
from src.export_utils import generate_apa7_bibliography
import io

load_dotenv()

st.set_page_config(page_title="SLR Search & Screen", layout="wide", page_icon="📚")

DEFAULT_FILE = "slr_screening.json"
GOALS_FILE = "research_goals.json"
SETTINGS_FILE = "llm_settings.json"
LABELS_FILE = "labels.json"

# Initialize session state
if 'papers' not in st.session_state:
    st.session_state.papers = load_json(DEFAULT_FILE)
if 'pending_results' not in st.session_state:
    st.session_state.pending_results = []  # Holding pen for searches
if 'research_goals' not in st.session_state:
    goals = load_json(GOALS_FILE)
    if not goals:
        goals = ["Game-based learning in CS", "Large Language Models in education", "Automated feedback for programming"]
    st.session_state.research_goals = goals
if 'llm_settings' not in st.session_state:
    settings = load_json(SETTINGS_FILE, default={
        "llm_type": "None",
        "gemini_api_key": os.getenv("GEMINI_API_KEY", ""),
        "ollama_url": "http://localhost:11434",
        "ollama_model": "llama3"
    })
    st.session_state.llm_settings = settings
if 'custom_labels' not in st.session_state:
    st.session_state.custom_labels = load_json(LABELS_FILE, default=[])
if 'show_relevance' not in st.session_state:
    st.session_state.show_relevance = st.session_state.llm_settings.get("show_relevance", True)
if 'theme' not in st.session_state:
    st.session_state.theme = "Dark"

def inject_styles():
    if st.session_state.theme == "Dark":
        bg_color = "#1e1e1e"
        card_bg = "#2d2d2d"
        text_color = "#ffffff"
        sub_text = "#bbbbbb"
        title_color = "#4dabf7"
        border_color = "#444444"
    else:
        bg_color = "#f8f9fa"
        card_bg = "#ffffff"
        text_color = "#212529"
        sub_text = "#495057"
        title_color = "#004085"
        border_color = "#dee2e6"

    st.markdown(f"""
        <style>
        .stApp {{ background-color: {bg_color}; }}
        .paper-card {{ 
            padding: 20px; 
            border-radius: 10px; 
            background-color: {card_bg}; 
            border: 1px solid {border_color};
            margin-bottom: 20px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.05);
            color: {text_color};
        }}
        .paper-title {{ color: {title_color}; font-weight: 800; font-size: 1.4em; }}
        .status-not-processed {{ border-left: 8px solid #6c757d; }}
        .status-included {{ border-left: 8px solid #28a745; }}
        .status-excluded {{ border-left: 8px solid #dc3545; }}
        .abstract-text {{ font-size: 0.95em; color: {sub_text}; line-height: 1.6; margin-top: 10px; }}
        .metadata {{ font-size: 0.85em; color: {sub_text}; font-weight: bold; }}
        .relevance-tag {{ padding: 4px 10px; border-radius: 12px; font-size: 0.8em; font-weight: bold; color: white; }}
        </style>
    """, unsafe_allow_html=True)

def sidebar_stats():
    st.sidebar.divider()
    st.sidebar.title("📊 Progress & Stats")
    
    total = len(st.session_state.papers)
    processed = sum(1 for p in st.session_state.papers if p.get('status', 'not processed') != 'not processed')
    included = sum(1 for p in st.session_state.papers if p.get('status') == 'included')
    exc_ta = sum(1 for p in st.session_state.papers if p.get('status') == 'excluded (Title/Abstract)')
    exc_ft = sum(1 for p in st.session_state.papers if p.get('status') == 'excluded (Full-Text)')
    
    st.sidebar.metric("Total Papers", total)
    st.sidebar.progress(processed / total if total > 0 else 0, text=f"Processed: {processed}/{total}")
    
    col1, col2 = st.sidebar.columns(2)
    col1.metric("✅ Included", included)
    col2.metric("🚫 Exc (T/A)", exc_ta)
    st.sidebar.metric("❌ Exc (F/T)", exc_ft)
    
    if st.sidebar.button("💾 Save All Progress", use_container_width=True):
        save_json(st.session_state.papers, DEFAULT_FILE)
        st.sidebar.success("Saved to JSON")

    st.sidebar.divider()
    st.sidebar.markdown("""
        <a href="http://localhost:8502" target="_blank">
            <button style="width:100%; border-radius:5px; height:3em; background-color:#2e7d32; color:white; border:none; cursor:pointer; font-weight:bold;">
                📊 View PRISMA Flowchart
            </button>
        </a>
        <p style='font-size: 0.8em; text-align: center; color: gray; margin-top: 5px;'>
            Note: Ensure PRISMA Generator is running (port 8502)
        </p>
    """, unsafe_allow_html=True)

def main():
    inject_styles()
    st.sidebar.title("🔍 Navigation")
    
    # Theme toggle
    theme_choice = st.sidebar.radio("🌓 Theme", ["Dark", "Light"], index=0 if st.session_state.theme == "Dark" else 1)
    if theme_choice != st.session_state.theme:
        st.session_state.theme = theme_choice
        st.rerun()

    page = st.sidebar.radio("Go to", ["Discovery", "Screening", "Export", "Settings"])
    
    sidebar_stats()

    if page == "Discovery":
        discovery_page()
    elif page == "Screening":
        screening_page()
    elif page == "Export":
        export_page()
    elif page == "Settings":
        settings_page()

def discovery_page():
    st.title("🌐 Paper Discovery")
    st.write("Search scientific databases and build your screening list.")
    
    with st.expander("🔍 Search Configuration", expanded=True):
        col_q, col_s = st.columns([4, 1])
        query = col_q.text_input("Global Search Query", placeholder="e.g., 'serious games' AND 'education'")
        
        if col_s.button("🪄 Suggested", help="Use AI to refine your query based on research goals"):
            if not st.session_state.research_goals:
                st.error("Please add Research Goals in Settings first.")
            else:
                with st.spinner("Generating suggested query..."):
                    suggested = get_refined_query(st.session_state.llm_settings, query or "", st.session_state.research_goals)
                    if suggested.startswith("Error"):
                        st.error(suggested)
                    else:
                        st.info(f"AI Suggestion: {suggested}")
                        # We don't automatically replace to let the user decide
        
        col1, col2 = st.columns([2, 1])
        source_name = col1.selectbox("Source", [
            "Semantic Scholar", "ArXiv", "Lens.org", 
            "Crossref", "Google Scholar", "Web of Science", "Scopus"
        ])
        limit = col2.number_input("Limit", min_value=1, max_value=500, value=50)
        
        years = st.slider("Year Range", 2000, 2026, (2018, 2025))
        clear_before = st.checkbox("Clear current results", value=False, help="Check this to discard previous searches before starting this one.")
        
        if st.button("Run Search", type="primary"):
            if not query:
                st.warning("Please enter a search query.")
            else:
                if clear_before:
                    st.session_state.pending_results = []
                
                # Source mapping
                source_classes = {
                    "Semantic Scholar": SemanticScholarSource,
                    "ArXiv": ArXivSource,
                    "Lens.org": LensSource,
                    "Crossref": CrossrefSource,
                    "Google Scholar": GoogleScholarSource,
                    "Web of Science": WebOfScienceSource,
                    "Scopus": ScopusSource
                }
                
                with st.spinner(f"Searching {source_name}..."):
                    try:
                        source_inst = source_classes[source_name]()
                        manager = SearchManager([source_inst])
                        
                        # Run search and collect results
                        new_results = list(manager.run_search(
                            query, 
                            limit=limit, 
                            start_year=years[0], 
                            end_year=years[1]
                        ))
                        
                        # APPEND to existing results
                        st.session_state.pending_results.extend(new_results)
                        
                        if new_results:
                            st.success(f"Added {len(new_results)} results. Total in holding pen: {len(st.session_state.pending_results)}")
                        else:
                            st.info("No results found or source not configured (check API keys).")
                    except Exception as e:
                        st.error(f"Error initializing {source_name}: {e}")
                st.rerun()

    with st.expander("📁 Import from External Source (Excel/CSV)", expanded=False):
        st.write("Upload a file from another database (e.g. Scopus, WoS) and map its columns.")
        uploaded_file = st.file_uploader("Upload Excel or CSV file", type=["xlsx", "xls", "csv"])
        if uploaded_file:
            try:
                if uploaded_file.name.endswith('.csv'):
                    df_import = pd.read_csv(uploaded_file)
                else:
                    df_import = pd.read_excel(uploaded_file)
                
                st.write(f"Found {len(df_import)} rows.")
                st.dataframe(df_import.head(3), use_container_width=True)
                
                st.subheader("Map Columns")
                cols = df_import.columns.tolist()
                
                def find_best_match(target, options):
                    target = target.lower()
                    for opt in options:
                        if target in opt.lower(): return opt
                    return None

                col_t, col_a, col_au = st.columns(3)
                t_match = find_best_match("title", cols)
                title_col = col_t.selectbox("Title (Required)", cols, index=cols.index(t_match) if t_match else 0)
                
                a_match = find_best_match("abstract", cols)
                abstract_col = col_a.selectbox("Abstract", ["None"] + cols, index=cols.index(a_match) + 1 if a_match else 0)
                
                au_match = find_best_match("author", cols)
                authors_col = col_au.selectbox("Authors", ["None"] + cols, index=cols.index(au_match) + 1 if au_match else 0)
                
                col_y, col_v, col_d = st.columns(3)
                y_match = find_best_match("year", cols)
                year_col = col_y.selectbox("Year", ["None"] + cols, index=cols.index(y_match) + 1 if y_match else 0)
                
                v_match = find_best_match("venue", cols) or find_best_match("journal", cols) or find_best_match("source title", cols)
                venue_col = col_v.selectbox("Venue/Journal", ["None"] + cols, index=cols.index(v_match) + 1 if v_match else 0)
                
                d_match = find_best_match("doi", cols)
                doi_col = col_d.selectbox("DOI", ["None"] + cols, index=cols.index(d_match) + 1 if d_match else 0)
                
                if st.button("🚀 Process & Import Excel Data", type="primary"):
                    imported = 0
                    duplicates = 0
                    for _, row in df_import.iterrows():
                        # Create author list from string if possible
                        authors_raw = row[authors_col] if authors_col != "None" and pd.notnull(row[authors_col]) else []
                        if isinstance(authors_raw, str):
                            # Try common separators
                            if ";" in authors_raw: authors = [a.strip() for a in authors_raw.split(";")]
                            elif "," in authors_raw: authors = [a.strip() for a in authors_raw.split(",")]
                            else: authors = [authors_raw.strip()]
                        else:
                            authors = authors_raw if isinstance(authors_raw, list) else []

                        paper = {
                            "title": str(row[title_col]) if pd.notnull(row[title_col]) else "No Title",
                            "abstract": str(row[abstract_col]) if abstract_col != "None" and pd.notnull(row[abstract_col]) else "",
                            "authors": authors,
                            "year": str(row[year_col]) if year_col != "None" and pd.notnull(row[year_col]) else "",
                            "venue": str(row[venue_col]) if venue_col != "None" and pd.notnull(row[venue_col]) else "",
                            "doi": str(row[doi_col]) if doi_col != "None" and pd.notnull(row[doi_col]) else "",
                            "source": f"Excel: {uploaded_file.name}",
                            "status": "not processed",
                            "comments": "not processed"
                        }
                        
                        if is_duplicate(paper, st.session_state.papers):
                            duplicates += 1
                        else:
                            st.session_state.papers.append(paper)
                            imported += 1
                    
                    update_prisma_metrics(imported, duplicates)
                    save_json(st.session_state.papers, DEFAULT_FILE)
                    st.success(f"✅ Imported {imported} papers from Excel. Skipped {duplicates} duplicates.")
                    st.rerun()
                    
            except Exception as e:
                st.error(f"Error reading file: {e}")

    if st.session_state.pending_results:
        st.divider()
        st.subheader(f"📥 Holding Pen ({len(st.session_state.pending_results)} papers)")
        
        df = pd.DataFrame(st.session_state.pending_results)
        # Reorder columns for better view
        cols = ["title", "year", "authors", "source", "venue", "doi"]
        display_cols = [c for c in cols if c in df.columns]
        st.dataframe(df[display_cols], use_container_width=True)
        
        col1, col2 = st.columns([1, 1])
        if col1.button("🚀 Import to Screening List", type="primary", use_container_width=True):
            imported = 0
            duplicates = 0
            for paper in st.session_state.pending_results:
                if is_duplicate(paper, st.session_state.papers):
                    duplicates += 1
                else:
                    paper["status"] = "not processed"
                    st.session_state.papers.append(paper)
                    imported += 1
            
            # Clear pending results after import
            st.session_state.pending_results = []
            
            # Update PRISMA metrics
            update_prisma_metrics(imported, duplicates)
            
            st.success(f"✅ Imported {imported} papers. Skipped {duplicates} duplicates.")
            st.rerun()

        if col2.button("🗑️ Clear All Pending Results", use_container_width=True):
            st.session_state.pending_results = []
            st.rerun()

def render_pagination_bar(total_pages, key_prefix):
    col1, col2, col3 = st.columns([1, 2, 1])
    
    with col1:
        if st.button("← Previous", key=f"{key_prefix}_prev", disabled=st.session_state.current_page <= 1, use_container_width=True):
            st.session_state.current_page -= 1
            st.rerun()
            
    with col2:
        # Use a number input for direct jumps, synced with session state
        new_page = st.number_input(
            f"Page of {total_pages}", 
            min_value=1, 
            max_value=total_pages, 
            value=st.session_state.current_page,
            key=f"{key_prefix}_input",
            label_visibility="collapsed"
        )
        if new_page != st.session_state.current_page:
            st.session_state.current_page = new_page
            st.rerun()
            
    with col3:
        if st.button("Next →", key=f"{key_prefix}_next", disabled=st.session_state.current_page >= total_pages, use_container_width=True):
            st.session_state.current_page += 1
            st.rerun()

def screening_page():
    st.title("📝 Screening Dashboard")
    
    if 'current_page' not in st.session_state:
        st.session_state.current_page = 1

    if not st.session_state.papers:
        st.info("No papers imported yet. Go to 'Discovery' to find and import papers.")
        return

    # Sidebar Filters (only shown on Screening page)
    with st.expander("🔍 Filter & Search", expanded=True):
        fcol1, fcol2, fcol3, fcol4 = st.columns([1, 1, 1, 2])
        filter_status = fcol1.selectbox("Status", ["All", "not processed", "included", "excluded (Title/Abstract)", "excluded (Full-Text)"])
        
        rel_options = ["HIGH", "MEDIUM", "LOW", "No Goals"]
        if st.session_state.show_relevance:
            filter_rel = fcol2.multiselect("Relevance", rel_options, default=rel_options)
        else:
            filter_rel = rel_options # Include all if hidden
            
        label_options = ["(Unlabeled)"] + st.session_state.custom_labels
        filter_labels = fcol3.multiselect("Labels", label_options)
        search_query = fcol4.text_input("Search Title or Abstract")

    # Process and Filter
    filtered_papers = []
    for i, p in enumerate(st.session_state.papers):
        p['_original_index'] = i
        rel_color, rel_label = calculate_relevance(p, st.session_state.research_goals)
        p['_rel_color'] = rel_color
        p['_rel_label'] = rel_label
        
        p_status = p.get('status', 'not processed')
        match_status = filter_status == "All" or p_status == filter_status
        match_search = not search_query or (search_query.lower() in p.get('title', '').lower() or search_query.lower() in (p.get('abstract') or '').lower())
        match_rel = rel_label in filter_rel
        
        # Label matching logic
        if not filter_labels:
            match_labels = True
        else:
            p_labels = p.get('labels', [])
            match_labels = any(l in p_labels for l in filter_labels if l != "(Unlabeled)") or \
                           ("(Unlabeled)" in filter_labels and not p_labels)
        
        if match_status and match_search and match_rel and match_labels:
            filtered_papers.append(p)

    if not filtered_papers:
        st.warning("No papers match your filters.")
        return

    # Batch display / Paging
    batch_size = 20
    total_pages = (len(filtered_papers) - 1) // batch_size + 1
    
    # Ensure current_page is within bounds after filtering
    if st.session_state.current_page > total_pages:
        st.session_state.current_page = max(1, total_pages)

    # Top Pagination
    render_pagination_bar(total_pages, "top")
    
    start_idx = (st.session_state.current_page - 1) * batch_size
    end_idx = start_idx + batch_size
    
    st.write(f"Showing papers {start_idx + 1} to {min(end_idx, len(filtered_papers))} of {len(filtered_papers)}")
    st.divider()

    for paper in filtered_papers[start_idx:end_idx]:
        orig_idx = paper['_original_index']
        paper_status = paper.get('status', 'not processed')
        status_class = f"status-{paper_status.split(' ')[0]}"
        
        rel_html = f'<span class="relevance-tag" style="background-color: {paper["_rel_color"]};">Relevance: {paper["_rel_label"]}</span>' if st.session_state.show_relevance else ""
        
        st.markdown(f"""
            <div class="paper-card {status_class}">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <span class="metadata">{paper.get('source', 'DB')} | {paper.get('year', 'N/A')} | {paper.get('venue', 'Publication')}</span>
                    {rel_html}
                </div>
                <div class="paper-title" style="margin-top: 5px;">{paper.get('title')}</div>
                <p class="abstract-text"><b>Abstract:</b> {paper.get('abstract') or 'No abstract available.'}</p>
            </div>
        """, unsafe_allow_html=True)
        
        c1, c2, c3, c4, c5 = st.columns([1.5, 1.5, 1, 2, 1])
        
        if c1.button("🚫 Exclude (T/A)", key=f"exc_ta_{orig_idx}", use_container_width=True):
            st.session_state.papers[orig_idx]['status'] = 'excluded (Title/Abstract)'
            save_json(st.session_state.papers, DEFAULT_FILE)
            st.rerun()
            
        if c2.button("❌ Exclude (F/T)", key=f"exc_ft_{orig_idx}", use_container_width=True):
            st.session_state.papers[orig_idx]['status'] = 'excluded (Full-Text)'
            save_json(st.session_state.papers, DEFAULT_FILE)
            st.rerun()
            
        if c3.button("✅ Include", key=f"inc_{orig_idx}", use_container_width=True):
            st.session_state.papers[orig_idx]['status'] = 'included'
            save_json(st.session_state.papers, DEFAULT_FILE)
            st.rerun()
        
        paper_labels = paper.get('labels', [])
        new_labels = c4.multiselect("Labels", options=st.session_state.custom_labels, default=paper_labels, key=f"labels_{orig_idx}")
        if new_labels != paper_labels:
            st.session_state.papers[orig_idx]['labels'] = new_labels
            save_json(st.session_state.papers, DEFAULT_FILE)
        
        pdf_url = paper.get('url')
        if pdf_url:
            c5.markdown(f'<a href="{pdf_url}" target="_blank"><button style="width:100%; border-radius:5px; height:2.5em; background-color:#6c757d; color:white; border:none; cursor:pointer; font-weight:bold;">📄 PDF/Link</button></a>', unsafe_allow_html=True)
        else:
            c5.button("No Link", disabled=True, key=f"no_link_{orig_idx}", use_container_width=True)
        
        st.divider()

    st.divider()
    # Bottom Pagination
    render_pagination_bar(total_pages, "bottom")

def settings_page():
    st.title("⚙️ Settings & Research Goals")
    
    tab1, tab2, tab3 = st.tabs(["🎯 Research Goals", "🏷️ Custom Labels", "🤖 LLM Configuration"])
    
    with tab1:
        st.subheader("🎯 Research Goals")
        st.write("Keywords defined here are used to calculate automated relevance scores and refine queries.")
        
        new_goal = st.text_input("Add New Goal (e.g., 'Large Language Models in education')")
        if st.button("➕ Add Goal") and new_goal:
            st.session_state.research_goals.append(new_goal)
            save_json(st.session_state.research_goals, GOALS_FILE)
            st.success(f"Added goal: {new_goal}")
            st.rerun()
        
        st.write("Current Goals:")
        if not st.session_state.research_goals:
            st.info("No research goals defined yet.")
        else:
            for idx, goal in enumerate(st.session_state.research_goals):
                cols = st.columns([4, 1])
                cols[0].write(f"- {goal}")
                if cols[1].button("🗑️", key=f"del_goal_{idx}"):
                    st.session_state.research_goals.pop(idx)
                    save_json(st.session_state.research_goals, GOALS_FILE)
                    st.rerun()
                
        st.divider()
        st.subheader("⚙️ UI Settings")
        show_rel = st.toggle("Show Automated Relevance Scores", value=st.session_state.show_relevance)
        if show_rel != st.session_state.show_relevance:
            st.session_state.show_relevance = show_rel
            st.session_state.llm_settings["show_relevance"] = show_rel
            save_json(st.session_state.llm_settings, SETTINGS_FILE)
            st.rerun()

        st.divider()
        st.subheader("🤖 Automation & Reset")
        
        col1, col2 = st.columns(2)
        
        if col1.button("⚡ Run Auto-Screening", help="Automatically include papers with HIGH relevance and exclude those with LOW relevance."):
            count_inc = 0
            count_exc = 0
            for p in st.session_state.papers:
                if p['status'] == 'not processed':
                    _, rel_label = calculate_relevance(p, st.session_state.research_goals)
                    if rel_label == "HIGH":
                        p['status'] = 'included'
                        p['comments'] = 'Auto-included (High Relevance)'
                        count_inc += 1
                    elif rel_label == "LOW":
                        p['status'] = 'excluded (Title/Abstract)'
                        p['comments'] = 'Auto-excluded (Low Relevance)'
                        count_exc += 1
            save_json(st.session_state.papers, DEFAULT_FILE)
            st.success(f"Auto-screened: {count_inc} Included, {count_exc} Excluded.")
            st.rerun()

        if col2.button("🧨 Reset All Decisions", type="secondary", help="Set all papers back to 'not processed'. DANGEROUS!"):
            for p in st.session_state.papers:
                p['status'] = 'not processed'
                p['comments'] = 'not processed'
            save_json(st.session_state.papers, DEFAULT_FILE)
            st.warning("All decisions have been reset.")
            st.rerun()

    with tab2:
        st.subheader("🏷️ Label Manager")
        st.write("Create custom labels to tag papers during screening.")
        
        new_label = st.text_input("Add New Label (e.g., 'Theory', 'Framework')")
        if st.button("➕ Add Label") and new_label:
            if new_label == "(Unlabeled)":
                st.error("'(Unlabeled)' is a reserved keyword.")
            elif new_label not in st.session_state.custom_labels:
                st.session_state.custom_labels.append(new_label)
                save_json(st.session_state.custom_labels, LABELS_FILE)
                st.success(f"Added label: {new_label}")
                st.rerun()
        
        st.write("Current Labels:")
        if not st.session_state.custom_labels:
            st.info("No custom labels defined yet.")
        else:
            for idx, label in enumerate(st.session_state.custom_labels):
                cols = st.columns([4, 1])
                cols[0].write(f"- {label}")
                if cols[1].button("🗑️", key=f"del_label_{idx}"):
                    st.session_state.custom_labels.pop(idx)
                    save_json(st.session_state.custom_labels, LABELS_FILE)
                    st.rerun()

    with tab3:
        st.subheader("🤖 LLM Configuration")
        st.write("Configure an LLM to help with query refinement and paper generation.")
        
        llm_type = st.selectbox("LLM Provider", ["None", "Gemini", "Ollama"], 
                               index=["None", "Gemini", "Ollama"].index(st.session_state.llm_settings.get("llm_type", "None")))
        
        st.session_state.llm_settings["llm_type"] = llm_type
        
        if llm_type == "Gemini":
            api_key = st.text_input("Gemini API Key", value=st.session_state.llm_settings.get("gemini_api_key", ""), type="password")
            st.session_state.llm_settings["gemini_api_key"] = api_key
            st.info("Get your API key from [Google AI Studio](https://aistudio.google.com/app/apikey)")
            
        elif llm_type == "Ollama":
            url = st.text_input("Ollama URL", value=st.session_state.llm_settings.get("ollama_url", "http://localhost:11434"))
            model = st.text_input("Model Name", value=st.session_state.llm_settings.get("ollama_model", "llama3"))
            st.session_state.llm_settings["ollama_url"] = url
            st.session_state.llm_settings["ollama_model"] = model
            st.info("Make sure Ollama is running locally and the model is pulled.")
            
        if st.button("💾 Save LLM Settings"):
            save_json(st.session_state.llm_settings, SETTINGS_FILE)
            st.success("LLM settings saved.")
            st.rerun()

    st.divider()
    st.subheader("📦 Cloud Portability (Import/Export)")
    st.write("Use these to move your progress between local dev and Streamlit Cloud.")
    
    col_exp, col_imp = st.columns(2)
    
    # Export
    full_state = {
        "papers": st.session_state.papers,
        "labels": st.session_state.custom_labels,
        "goals": st.session_state.research_goals,
        "settings": st.session_state.llm_settings
    }
    state_json = json.dumps(full_state, indent=4, ensure_ascii=False)
    col_exp.download_button(
        "📤 Download Full Progress (JSON)",
        data=state_json,
        file_name="slr_full_progress.json",
        mime="application/json",
        use_container_width=True
    )
    
    # Import
    uploaded_state = col_imp.file_uploader("📥 Upload Progress File", type=["json"])
    if uploaded_state:
        try:
            new_state = json.load(uploaded_state)
            if st.button("🔄 Restore This State", type="primary", use_container_width=True):
                st.session_state.papers = new_state.get("papers", [])
                st.session_state.custom_labels = new_state.get("labels", [])
                st.session_state.research_goals = new_state.get("goals", [])
                st.session_state.llm_settings = new_state.get("settings", {})
                
                # Persist to local "ephemeral" disk just in case
                save_json(st.session_state.papers, DEFAULT_FILE)
                save_json(st.session_state.custom_labels, LABELS_FILE)
                save_json(st.session_state.research_goals, GOALS_FILE)
                save_json(st.session_state.llm_settings, SETTINGS_FILE)
                
                st.success("State restored successfully!")
                st.rerun()
        except Exception as e:
            col_imp.error(f"Invalid file: {e}")

def export_page():
    st.title("📤 Export Results")
    st.write("Select the subsets of papers you want to export and choose your format.")
    
    if not st.session_state.papers:
        st.info("No papers available to export. Go to 'Discovery' to find and import papers.")
        return

    with st.expander("📊 1. Select Data to Export", expanded=True):
        st.write("Choose which paper statuses to include in your export:")
        col1, col2 = st.columns(2)
        
        inc_included = col1.checkbox("✅ Included", value=True)
        inc_exc_ta = col1.checkbox("🚫 Excluded (Title/Abstract)", value=False)
        inc_exc_ft = col2.checkbox("❌ Excluded (Full-Text)", value=False)
        inc_not_proc = col2.checkbox("⏳ Not Processed", value=False)
        
        selected_statuses = []
        if inc_included: selected_statuses.append("included")
        if inc_exc_ta: selected_statuses.append("excluded (Title/Abstract)")
        if inc_exc_ft: selected_statuses.append("excluded (Full-Text)")
        if inc_not_proc: selected_statuses.append("not processed")

    # Filter papers
    papers_to_export = [p for p in st.session_state.papers if p.get('status') in selected_statuses]
    
    st.subheader(f"📄 2. Generate Export ({len(papers_to_export)} papers selected)")
    
    if not papers_to_export:
        st.warning("No papers match your selection. Please check the boxes above.")
        return
        
    # Prepare DataFrame for CSV/Excel
    df_export = pd.DataFrame(papers_to_export)
    # Reorder and clean columns if they exist
    cols_to_keep = ['title', 'authors', 'year', 'venue', 'abstract', 'status', 'labels', 'doi', 'url', 'source']
    # Ensure all columns exist in df
    for c in cols_to_keep:
        if c not in df_export.columns:
            df_export[c] = None
            
    df_export = df_export[cols_to_keep]
    # Clean lists in 'authors' and 'labels' column for Excel/CSV
    df_export['authors'] = df_export['authors'].apply(lambda x: ", ".join(x) if isinstance(x, list) else x)
    df_export['labels'] = df_export['labels'].apply(lambda x: ", ".join(x) if isinstance(x, list) else x)
    
    col_csv, col_xlsx, col_apa = st.columns(3)
    
    # 1. CSV Export
    csv_data = df_export.to_csv(index=False).encode('utf-8')
    col_csv.download_button(
        label="📥 Download CSV",
        data=csv_data,
        file_name="slr_export.csv",
        mime="text/csv",
        use_container_width=True
    )
    
    # 2. Excel Export
    buffer = io.BytesIO()
    try:
        with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
            df_export.to_excel(writer, index=False, sheet_name='SLR Data')
        col_xlsx.download_button(
            label="📥 Download Excel",
            data=buffer.getvalue(),
            file_name="slr_export.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )
    except Exception as e:
        col_xlsx.error(f"Excel export failed. Ensure 'openpyxl' is installed: {e}")
    
    # 3. APA 7 Export
    apa7_text = generate_apa7_bibliography(papers_to_export)
    col_apa.download_button(
        label="📄 Download APA 7 (.txt)",
        data=apa7_text.encode('utf-8'),
        file_name="slr_bibliography_apa7.txt",
        mime="text/plain",
        use_container_width=True
    )

if __name__ == "__main__":
    main()
