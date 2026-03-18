[![Review Assignment Due Date](https://classroom.github.com/assets/deadline-readme-button-22041afd0340ce965d47ae6ef1cefeee28c7c493a6346c4f15d667ab976d596c.svg)](https://classroom.github.com/a/H1My89Vo)

## *Authors: Dylan Timbrook, Evan Crooks*
# Overview:
A Project designed to implement document translation and conversation through in Google Cloud environment using ...  
- Streamlit : Frontend UI for uploading/indexing documents, and asking questions.
- Langgraph : Backend to build state graph, processes queries and returns responses. Uses ReAcT tool pattern
  - embeds and indexes documents using HNSW algorithm with COSINE similarity
  - implements thread_ids for session memory
  - utilizes Gemini 2.5 and google's embeddings-model-001
- Translator Service : Adapted from [Harsh-4870's](https://github.com/harsh4870/Docker-NLP) NLP, serving as an API endpoint for langgraph to use as MCP tool
- Milvus : Data Collection Store to store indexed documents


# Milvus GKE
download folder from - [Milvus-GKE](https://github.com/14-825-GenAI-and-LLM/rag-system-on-gke/tree/main/milvus-gke) 
Upload to GKE, navigate to folder and run `terraform apply`, following prompts  
To see services:  
- `kubectl get pods` - get running pods in namespace  
- `kubectl get services` - list all services  
- `kubectl get service milvus-gke` - the service terraform creates  
* Helpful Hint : Resize cluster to 0 nodes to avoid having to run terraform destroy to bring down costs when not using * (will still use persistent disk space)  
# Deploying on GKE
1. Translator Service (navigate to Dockerfile directory first)  
- To stop a running container: `docker stop brave_leakey ` where brave_leakey is the container name (list containers with `docker ps`)  
- Deploy: ``` gcloud run deploy translator-service   --source .   --platform managed   --region us-east1   --allow-unauthenticated   --port 8080 ```  
2. Langgraph (navigate to Dockerfile directory first)  
- Build Image ```gcloud builds submit --tag us-central1-docker.pkg.dev/$(gcloud config get-value project)/final-proj/langgraph-backend .```
- Deploy ```gcloud run deploy langgraph-backend    --image us-central1-docker.pkg.dev/cmu-gen-ai/final-proj/langgraph-backend    --region us-central1    --memory 4Gi    --cpu 2    --cpu-boost    --port 8000    --env-vars-file .env    --allow-unauthenticated```
3. Streamlit Frontend (navigate to Dockerfile directory first)
- set the env var BACKEND_URL to match Langgraph Service URL` BACKEND_URL=$(gcloud run services describe langgraph-backend --format='value(status.url)' --region us-central1) `  
- Build image ```gcloud builds submit --tag us-central1-docker.pkg.dev/cmu-gen-ai/final-proj/streamlit-frontend . ```  
- Deploy ``` gcloud run deploy streamlit-frontend   --image us-central1-docker.pkg.dev/cmu-gen-ai/final-proj/streamlit-frontend   --region us-central1   --set-env-vars "BACKEND_URL=$BACKEND_URL"   --allow-unauthenticated ```

# Assessment and Limitations  
1. the ReAcT pipeline we implemented tends to result in unintended attributions in referencing sources. Gemini appears to inject its' own sources, or improperly attribute irrelevant sources when there is a lack of data in the data store. Having a larger, robust data store coupled with improved prompt engineering would mitigate this issue
2. The translator service with FastMCP made our overall query time for translation significantly faster than a simple use of an LLM to translate a response without use of a tool
3. When data exists in the data store, or a response within the session matches something the user is asking about, the state graph makes it incredibly easy to return a response with minimum modification and high consistency
4. For scalable production applications - we would want to implement long-term memory, and authentication at every stage. The current dev implementation is not secure and could not be deployed in production safely. Implementing OAuth, firewalling, and auto scaling of the Streamlit/Langgraph applications would be beneficial
   - We could also explore implementing different versions of this stack for differently authenticated users, giving certain users access to more robustly indexed data, or specific data stores associated with their accounts in some kind of subscription based model to enable data sandboxing. This would involve implementing LLM-Guard or something similar to enforce data privacy and prevent unauthorized accesses
# Assumptions
- Cannot simply ask to summarize a document reliably. The application relies on the user asking a meaningful question about the data they submit. Adding sentiment analysis, or text summarization would better facilitate this goal.
- We are not using LLM-Guard so the assumption is that users are not employing any type of prompt engineering
- We assume ...
  - that the user selects the right category for the question
  - that a PDF is able to be parsed, and that all research documents are available as PDF files
  - there is enough data in the vector store to answer a specific question
# Trade-Offs
- Langgraph is open source and has some outdated documentation. It was difficult to implement at first, and varies greatly in implementation based on python version and packages imported.
- Streamlit can be limiting in scope of UI features on its' own. A more robust application might include other features, or use an iframed streamlit chat application inside another, more robust web app 

# System Architecture Diagram:
![system architecture diagram](./system-architecture-diagram.png)
(illustrated w/ https://draw.io/)

# Indexing Algorithm Comparison
![system architecture diagram](./system-architecture-diagram.png)
(illustrated w/ https://draw.io/)
As you can see in the above captures, HNSW performed faster than IVF_PQ when indexing and embedding all 30 PDF documents using 'indexing.py'.
