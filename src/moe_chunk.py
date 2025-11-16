from dataclasses import dataclass
from typing import List, Dict, Any
import re

@dataclass
class MOEChunk:
    """Represents a chunk of MOE document."""
    chunk_id: str
    text: str
    section: str
    start_char: int
    end_char: int

class MOEChunker:
    """Chunks MOE documents into manageable pieces."""
    TEMPLATE = "Identify Chunks where the law may have gaps based with the following statements: "
    
    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50):
        """
        Args:
            chunk_size: Target size of each chunk in characters
            chunk_overlap: Overlap between chunks for context
        """
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
    
    def chunk_file(self, file_path: str) -> List[MOEChunk]:
        """
        Chunk a text file into pieces.
        
        Args:
            file_path: Path to MOE text file
            
        Returns:
            List of MOEChunk objects
        """
        # Load file
        with open(file_path, 'r', encoding='utf-8') as f:
            text = f.read()
        
        chunks = []
        start = 0
        
        while start < len(text):
            # Calculate end position
            end = start + self.chunk_size
            
            # If not at the end, try to break at sentence boundary
            if end < len(text):
                # Look for sentence break (period, newline)
                sentence_end = max(
                    text.rfind('. ', start, end),
                    text.rfind('.\n', start, end)
                )
                if sentence_end > start + self.chunk_size // 2:
                    end = sentence_end + 1
            
            # Extract chunk text
            chunk_text = f"{MOEChunker.TEMPLATE} {text[start:end].strip()}"
            
            if chunk_text:
                chunks.append(MOEChunk(
                    chunk_id=f"chunk_{len(chunks):04d}",
                    text=chunk_text,
                    section=f"Position_{start}",
                    start_char=start,
                    end_char=end
                ))
            
            # Move start with overlap
            start = end - self.chunk_overlap
        
        print(f"✓ Created {len(chunks)} chunks from {file_path}")
        return chunks