import os
import ollama
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_ollama import OllamaEmbeddings, ChatOllama
from langchain_community.vectorstores import Chroma
from langchain_core.prompts import ChatPromptTemplate
from langchain_community.document_loaders import DirectoryLoader, TextLoader
from dotenv import load_dotenv
import shutil

load_dotenv()


# Step 1: Load codebase

project_path = os.getenv("PROJECT_PATH")
# allow passing a different path via environment or command line later
if not project_path:
    raise ValueError("PROJECT_PATH environment variable must be set to the target code directory")

# load all Python files under the project, recursively, so nested packages are included
class SafeTextLoader(TextLoader):
    def load(self):
        try:
            return super().load()
        except Exception as e:
            print(f"Error Loading {self.file_path}: {e}")
            return []

all_files = []
for root, dirs, files in os.walk(project_path):
    if "env" in dirs:
        dirs.remove("env")
    if "venv" in dirs:
        dirs.remove("venv")
    for f in files:
        if f.endswith(".py"):
            all_files.append(os.path.join(root, f))

loader = DirectoryLoader("", glob="*", recursive=False, loader_cls=SafeTextLoader)
loader.file_paths=all_files
documents = loader.load()
print(f"Loaded {len(documents)} documents from {project_path}")


# Step 2: Split documents into chunks
text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=1000,
    chunk_overlap=200,
    length_function=len,
    is_separator_regex=False
)
chunks = text_splitter.split_documents(documents)
print(f"Split documents into {len(chunks)} chunks")


# Step 3: Initialize embeddings
embedding_model = "nomic-embed-text"
embeddings = OllamaEmbeddings(model=embedding_model)
print(f"Initialized embeddings with model: {embedding_model}")

# Step 4: Create / load vector database
# store the vector database inside the project folder to avoid mixing
chroma_path = os.path.join(project_path, "readme_db")

#check if directory exists
def get_vectorstore(chroma_path, embeddings, chunks, project_path):
    if os.path.exists(chroma_path) and os.listdir(chroma_path):
        chroma_time = os.path.getmtime(chroma_path)
        project_time = os.path.getmtime(project_path)
        if project_time > chroma_time:
            vectorstore = Chroma.from_documents(
                documents=chunks,
                embedding=embeddings,
                persist_directory=chroma_path
        )
            vectorstore.persist()
        else:
            vectorstore = Chroma(persist_directory=chroma_path, embedding_function=embeddings)

    else:
        vectorstore = Chroma.from_documents(
            documents=chunks,
            embedding=embeddings,
            persist_directory=chroma_path
        )
        vectorstore.persist()

    return vectorstore


vectorstore = get_vectorstore(chroma_path, embeddings, chunks, project_path)

# Step 5: Initialize Ollama Chat Model
llm = ChatOllama(
    model="qwen3:8b",
    temperature=0,
    num_ctx=9783
)
print("Ollama Chat model initialized")


# Step 6: Setup retriever
retriever = vectorstore.as_retriever(
    search_type="similarity",
    search_kwargs={"k": 10}  # top 10 relevant chunks
)
print("Retriever initialized")


# Step 7: Define prompt template
template = """
You are an expert at writing professional README.md files. 
Using the codebase context below, create a clear, structured, and markdown-ready README.

Codebase context:
{codebase_context}

Please generate a README with the following sections:
- Project Title
- Description
- Installation
- Usage
- Features
- Example
- File / Project Structure
"""
prompt = ChatPromptTemplate.from_template(template)
print("Prompt template created")


# Step 8: Generate README function
def generate_readme(user_question: str):
    # Retrieve relevant chunks from vector DB
    retrieved_docs = retriever.invoke(user_question)
    codebase_context = "\n\n".join([doc.page_content for doc in retrieved_docs])

    # Run the RAG chain
    prompt_text = prompt.format(codebase_context=codebase_context)
    response = llm.invoke([{"role": "user", "content": prompt_text}])
    result = response.content
    return result

# Step 9: Run and save README
user_question = "Generate a professional README for this project on what this project does and also include this link which shows step by step to install ollama and qwen3:8b model 'https://www.freecodecamp.org/news/build-a-local-ai/'."
readme_text = generate_readme(user_question)

# Print result
print(readme_text)

# Save to README.md
with open(os.path.join(project_path, "README.md"), "w", encoding="utf-8") as f:
    f.write(readme_text)

print("README.md generated successfully!")