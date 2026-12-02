# Setup
import os
import time
import requests
import pandas as pd
from typing import List
from pymilvus import MilvusClient, DataType
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

# --- CONFIGURATION ---
# Secrets and endpoints come from the environment (or a local .env file),
# never from source code. See .env.example at the repo root.
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

MILVUS_URI = os.getenv("MILVUS_URI", "http://localhost:19530")
if not os.getenv("GOOGLE_API_KEY"):
    raise SystemExit("GOOGLE_API_KEY is not set. Export it or add it to .env.")

#Change name of DB
DIMENSION = 1536  # output_dimensionality requested from gemini-embedding-001 below
EMB_MODEL = "models/gemini-embedding-001"

FILENAMES_WITH_URLS = {"https://link.springer.com/book/10.1007/978-3-319-19551-3": "AI1.pdf", 
                       "https://www.sciencedirect.com/science/article/pii/S0952197622005711/": "AI2.pdf",
                       "https://sabapub.com/index.php/jaai/article/view/1053": "AI3.pdf",
                       "https://www.nature.com/articles/s41591-024-03434-4": "AI4.pdf",
                       "https://www.sciencedirect.com/science/article/pii/S2666920X23000103": "AI5.pdf",
                       "https://www.sciencedirect.com/science/article/pii/S0893395224002667": "AI6.pdf",
                       "https://ieeexplore.ieee.org/abstract/document/10148662?casa_token=iKKGxwX71OkAAAAA:wgoMeCAEf0kILelH5GCAjKrijaHaJLaKjmIdqvPATVSIFSp_tLZkiyEtV6w9Yw9S826bGuVgSPs" : "AI7.pdf",
                       "https://www.sciencedirect.com/science/article/pii/S0963868724000672" : "AI8.pdf",
                       "https://www.cell.com/the-innovation/fulltext/S2666-6758(24)00129-2" : "AI9.pdf",
                       "https://www.sciencedirect.com/science/article/pii/S2211467X22002115" : "AI10.pdf",
                       "https://www.sciencedirect.com/science/article/pii/S1574013722000120" : "S1.pdf",
                       "https://ieeexplore.ieee.org/abstract/document/9880528?casa_token=n6YUpiDCLMwAAAAA:3kOmUFFMv2zf1jlb20iwCLA62F5sUfM84G6Vpi5Yn-O7J5Jva8jmPLB4Rz96nPSzGS2PDuSMh1o" : "S2.pdf",
                       "https://ieeexplore.ieee.org/abstract/document/10021112?casa_token=ZRVt4jrXKW4AAAAA:wgVlLTnbkq-Z632n8bAW_GyStOOK94Namng0JyJMQ9_rpgaS1wUX2FzWgwwl54gJ1Ett5T_A9NY" : "S3.pdf",
                       "http://ieeexplore.ieee.org/abstract/document/11029384?casa_token=Ri2HxIyZlckAAAAA:3tgygtmhGc4SjtaYOAnxFj4SH2nG-2e_rEBSeOih4LtR2h50WUbFOE7rVC8wN-1H38ULG7ctToU" : "S4.pdf",
                       "https://www.sciencedirect.com/science/article/pii/S2096720922000070" : "S5.pdf",
                       "https://www.allmultidisciplinaryjournal.com/uploads/archives/20241231183341_F-24-249.1.pdf" : "S6.pdf",
                       "https://www.sciencedirect.com/science/article/pii/S1084804523000401" : "S7.pdf",
                       "https://www.authorea.com/doi/full/10.22541/au.166385206.63311335" : "S8.pdf",
                       "https://d1wqtxts1xzle7.cloudfront.net/100604849/Network_Security_Concepts_Dangers_and_Defend_Best_Practical_PB-libre.pdf" : "S9.pdf",
                       "https://ieeexplore.ieee.org/abstract/document/9902998" : "S10.pdf",
                       "https://www.sciencedirect.com/science/article/abs/pii/S0889490697853884" : "O1.pdf",
                       "https://journals.sagepub.com/doi/abs/10.4187/respcare.04491229" : "O2.pdf",
                       "https://researchonline.rca.ac.uk/384/" : "O3.pdf",
                       "https://pmc.ncbi.nlm.nih.gov/articles/PMC3178846/" : "O4.pdf",
                       "https://dl.acm.org/doi/abs/10.1145/587078.587096" : "O5.pdf",
                       "https://dialnet.unirioja.es/descarga/articulo/2729061.pdf" : "O6.pdf",
                       "https://journals.sagepub.com/doi/abs/10.4187/respcare.04491222" : "O7.pdf",
                       "https://publicationsncte.org/docserver/fulltext/ce/44/8/collegeenglish13668.pdf?expires=1771741799&id=id&accname=n-100483&checksum=7CB3DF3D27EE81C1D8226D4F6E7DD979" : "O8.pdf",
                       "https://karger.com/ced/article-abstract/18/2/135/56867/How-to-Write-a-Research-Paper?redirectedFrom=fulltext" : "O9.pdf",
                       "https://pmc.ncbi.nlm.nih.gov/articles/PMC1239019/" : "O10.pdf",
                          
                       }


# Initialize Embedding Model and Milvus Client
embeddings_model = GoogleGenerativeAIEmbeddings(model=EMB_MODEL, output_dimensionality=DIMENSION)
client = MilvusClient(uri=MILVUS_URI)

print("Setup Complete. Connected to Milvus.")


# ========================================================================
# Loading and Chunking (locally)
# ========================================================================
# TODO: Update to parse PDFs into chunks
def load_and_chunk(urls):
    all_chunks = []
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=200, chunk_overlap=120)
    
    for url in urls:
        print(f"Downloading {url.split('/')[-1]}...")
        response = requests.get(url)
        if response.status_code == 200:
            chunks = text_splitter.split_text(response.text)
            all_chunks.extend(chunks)
        else:
            print(f"Failed to download {url}")
            
    print(f"Total Chunks prepared: {len(all_chunks)}")
    return all_chunks

# ========================================================================
# Helper Functions
# ========================================================================
def create_collection(collection, reset=False):
    if reset:
        client.drop_collection(collection)
    
    schema = client.create_schema(auto_id=True, enable_dynamic_field=True)
    
    schema.add_field(field_name="id", datatype=DataType.INT64, is_primary=True)
    
    schema.add_field(
        field_name="vector", 
        datatype=DataType.FLOAT_VECTOR, 
        dim=DIMENSION
    )
    
    schema.add_field(
        field_name="text", 
        datatype=DataType.VARCHAR, 
        max_length=65535
    )

    schema.add_field(
        field_name="url",
        datatype=DataType.VARCHAR,
        max_length=65535
    )

    schema.add_field(
        field_name="title",
        datatype=DataType.VARCHAR,
        max_length=65535
    )
    
    client.create_collection(
        collection_name=collection, 
        schema=schema
    )
    
    print(f"Collection '{collection}' reset successfully.")
    
def run_benchmark(index_type, index_params, collection):
    print(f"\n--- STARTING {index_type} BENCHMARK ---")
    
    # Measure Ingestion (Embedding + Batched Insertion)
    ingest_t, count = embed_and_insert(raw_chunks)
    
    # Measure Indexing Time
    print(f"Building {index_type} index...")
    idx_start = time.time()
    client.create_index(
        collection_name=collection,
        field_name="vector",
        index_params={
            "index_type": index_type, 
            "metric_type": "COSINE", 
            "params": index_params
        }
    )
    indexing_time = time.time() - idx_start
    # Final stats
    stats = client.get_collection_stats(collection_name=collection)
    print(stats)
    print(f"Ingest Time: {ingest_t:.2f}s | Indexing Time: {indexing_time:.2f}s")
    
    return {
        "Algorithm": index_type,
        "Ingest Time (s)": ingest_t,
        "Indexing Time (s)": indexing_time,
        "Total Time (s)": ingest_t + indexing_time,
        "Rows": count
    }

def get_embeddings(data):
    """
    Abstracts embedding logic. 
    Accepts a single string (query) or a list of strings (documents).
    """
    try:
        if isinstance(data, str):
            return embeddings_model.embed_query(data)
        elif isinstance(data, list):
            return embeddings_model.embed_documents(data)
    except Exception as e:
        print(f"Embedding error: {e}")
        raise e
    
def embed_and_insert(chunks, collection_name_param):
    start_time = time.time()
    gemini_batch_size = 50   
    milvus_batch_size = 500  
    current_insert_data = []
    total_inserted = 0
    
    print(f"Starting ingestion for {len(chunks)} chunks...")
    
    for i in range(0, len(chunks), gemini_batch_size):
        batch = chunks[i : i + gemini_batch_size]
        try:
            vectors = get_embeddings(batch) 
            
            for j, vec in enumerate(vectors):
                current_insert_data.append({
                    "vector": vec, 
                    "text": batch[j]
                })
            
            if len(current_insert_data) >= milvus_batch_size:
                # FIX: Added timeout=60 to allow Milvus more time to breathe
                client.insert(
                    collection_name=collection_name_param, 
                    data=current_insert_data,
                    timeout=60 
                )
                total_inserted += len(current_insert_data)
                current_insert_data = [] 
            
            # Reduced sleep slightly to 0.8s to speed up the loop 
            # while respecting Gemini limits
            time.sleep(0.8) 
            
        except Exception as e:
            if "429" in str(e) or "503" in str(e):
                print("Rate limit hit, sleeping for 60s...")
                time.sleep(60)
            else:
                # This will catch that 'context deadline exceeded' if it persists
                print(f"Critical error during insertion: {e}")
                break
                
    if current_insert_data:
        # FIX: Added timeout=60 here as well for the final batch
        client.insert(
            collection_name=collection_name_param, 
            data=current_insert_data,
            timeout=60
        )
        total_inserted += len(current_insert_data)

    return time.time() - start_time, total_inserted

# ========================================================================
# Index Creation (if data in data store)
# ========================================================================
def create_index_only(index_type, index_params_dict):
    """Indexes the existing data and measures time."""
    print(f"Building {index_type} index...")
    
    # Initialize the specialized IndexParams object
    index_params = client.prepare_index_params()
    
    # Add the configuration to the object
    index_params.add_index(
        field_name="vector",
        index_type=index_type,
        metric_type="COSINE",
        params=index_params_dict
    )
    
    # Create the index using the object, not a dict
    idx_start = time.time()
    client.create_index(
        collection_name=COLLECTION_NAME,
        index_params=index_params
    )
    indexing_time = time.time() - idx_start
    
    print(f"Indexing complete in {indexing_time:.2f}s")
    return indexing_time


# ========================================================================
# Index Params
# ========================================================================
