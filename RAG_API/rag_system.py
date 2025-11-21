import os
import pickle
import faiss  # Make sure faiss-cpu or faiss-gpu is installed
from PyPDF2 import PdfReader
from dotenv import load_dotenv
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_community.vectorstores import FAISS
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableParallel, RunnablePassthrough, RunnableLambda
from langchain_core.output_parsers import StrOutputParser
from langchain_core.messages import HumanMessage, AIMessage
from langchain.memory import ConversationBufferMemory

load_dotenv()

class RAGSystem:
    def __init__(self, pdf_path, google_api_key=None):
        self.pdf_path = os.path.abspath(pdf_path)
        self.google_api_key = google_api_key
        self.index_path = self.pdf_path + ".faiss"
        self.embeddings_path = self.pdf_path + ".embeddings.pkl"
        self.initialize_system()
    
    def initialize_system(self):
        if self.google_api_key:
            os.environ["GOOGLE_API_KEY"] = self.google_api_key

        if not os.path.exists(self.pdf_path):
            raise FileNotFoundError(f"PDF file not found at {self.pdf_path}")

        CACHE_DIR = os.path.join(os.path.dirname(__file__), 'cache')
        os.makedirs(CACHE_DIR, exist_ok=True)
        self.vector_store_path = os.path.join(CACHE_DIR, os.path.basename(self.pdf_path) + ".faiss_store.pkl")

        if os.path.exists(self.vector_store_path):
            print(f"[DEBUG] Loading vector store from disk for {self.pdf_path}")
            with open(self.vector_store_path, "rb") as f:
                self.vector_store = pickle.load(f)
        else:
            text = self.extract_text_from_pdf(self.pdf_path)
            print(f"[DEBUG] Extracted text length: {len(text)}")

            chunks = self.process_pdf_text(text)
            print(f"[DEBUG] Number of chunks created: {len(chunks)}")

            embeddings = HuggingFaceEmbeddings(model_name='sentence-transformers/all-MiniLM-L6-v2')
            self.vector_store = FAISS.from_documents(chunks, embeddings)

            print(f"[DEBUG] Saving vector store to disk for {self.pdf_path}")
            with open(self.vector_store_path, "wb") as f:
                pickle.dump(self.vector_store, f)

        self.retriever = self.vector_store.as_retriever(search_type="similarity", search_kwargs={"k": 4})

        self.memory = ConversationBufferMemory(
            return_messages=True,
            output_key='answer',
            input_key='question'
        )

        self.qa_chain = self.build_qa_chain()

    def extract_text_from_pdf(self, pdf_path):
        try:
            text = ""
            with open(pdf_path, 'rb') as file:
                pdf_reader = PdfReader(file)
                for page_num, page in enumerate(pdf_reader.pages):
                    page_text = page.extract_text()
                    print(f"[DEBUG] PyPDF2 page {page_num} text length: {len(page_text) if page_text else 0}")
                    if page_text:
                        text += page_text + "\n"
            if not text.strip():
                raise ValueError("Extracted PDF text is empty")
            return text
        except Exception as e:
            raise Exception(f"Error reading PDF with PyPDF2: {e}")

    def process_pdf_text(self, text):
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            separators=["\n\n", "\n", " "]
        )
        return splitter.create_documents([text])

    def create_vector_store(self, chunks):
        embeddings = HuggingFaceEmbeddings(
            model_name='sentence-transformers/all-MiniLM-L6-v2'
        )
        return FAISS.from_documents(chunks, embeddings)

    def format_docs(self, retrieved_docs):
        return "\n\n".join(doc.page_content for doc in retrieved_docs)

    def load_memory(self, _):
        stored_messages = self.memory.load_memory_variables({})['history']
        return stored_messages

    def save_memory(self, input_output):
        input_text = input_output['question']
        output_text = input_output['answer']
        self.memory.save_context(
            {"question": input_text},
            {"answer": output_text}
        )
        return input_output['answer']

    def build_qa_chain(self):
        prompt = ChatPromptTemplate.from_messages([
            ("system", """You are a helpful assistant.
            Answer ONLY from the provided PDF document context and conversation history.
            If the context is insufficient to answer the question, just say you don't know.
            Provide detailed answers when possible and cite relevant information from the context.

            Context from PDF:
            {context}"""),
            MessagesPlaceholder(variable_name="chat_history"),
            ("human", "{question}"),
        ])

        llm = ChatGoogleGenerativeAI(model='gemini-2.5-flash')

        conversational_qa_chain = (
            RunnableParallel({
                "context": self.retriever | RunnableLambda(self.format_docs),
                "question": RunnablePassthrough(),
                "chat_history": RunnableLambda(self.load_memory)
            })
            | prompt
            | llm
            | StrOutputParser()
        )

        return (
            RunnableParallel({
                "question": RunnablePassthrough(),
                "answer": conversational_qa_chain
            })
            | RunnableLambda(self.save_memory)
        )

    def ask_question(self, question):
        return self.qa_chain.invoke(question)