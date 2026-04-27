def format_apa7(paper):
    """Formats a single paper dictionary into an APA 7 reference string."""
    # 1. Authors
    authors = paper.get('authors', [])
    author_str = ""
    if not authors:
        author_str = "Anonymous."
    elif len(authors) == 1:
        author_str = authors[0] if authors[0].endswith('.') else f"{authors[0]}."
    elif len(authors) == 2:
        author_str = f"{authors[0]}, & {authors[1]}"
        if not author_str.endswith('.'):
            author_str += "."
    elif len(authors) > 20:
        author_str = ", ".join(authors[:19]) + ", ... " + authors[-1]
        if not author_str.endswith('.'):
            author_str += "."
    else:
        author_str = ", ".join(authors[:-1]) + f", & {authors[-1]}"
        if not author_str.endswith('.'):
            author_str += "."
        
    # 2. Year
    year = paper.get('year')
    year_str = f"({year})." if year else "(n.d.)."
    
    # 3. Title
    title = paper.get('title', 'Untitled')
    # Sentence case title basic handling
    title_str = f"{title}." if not title.endswith('.') else title
    
    # 4. Venue
    venue = paper.get('venue')
    venue_str = f"{venue}." if venue else ""
    
    # 5. DOI/URL
    doi = paper.get('doi')
    url = paper.get('url')
    link_str = ""
    if doi:
        if not doi.startswith('http'):
             doi = f"https://doi.org/{doi}"
        link_str = doi
    elif url:
        link_str = url
        
    # Combine pieces
    parts = [author_str, year_str, title_str]
    if venue_str:
        parts.append(venue_str)
    if link_str:
        parts.append(link_str)
        
    return " ".join(parts)

def generate_apa7_bibliography(papers):
    """Generates a full APA 7 bibliography string from a list of papers, sorted by author."""
    formatted_papers = []
    for paper in papers:
        formatted_papers.append(format_apa7(paper))
    
    # Sort alphabetically
    formatted_papers.sort()
    
    # Join with double newlines
    return "\n\n".join(formatted_papers)
