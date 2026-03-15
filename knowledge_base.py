"""
知识库服务类
用于管理文件上传、MD5校验和向量数据库存储
"""
import hashlib
import os
import subprocess
from datetime import datetime
import dashscope

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_community.embeddings import DashScopeEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyPDFLoader, Docx2txtLoader
from PIL import Image
import pytesseract
import cv2
import numpy as np

import config_data as config


class KnowledgeBaseService(object):
    def __init__(self):
        # 加载环境变量
        load_dotenv()
        
        # 兼容两种环境变量命名方式
        api_key = os.getenv("DASHSCOPE_API_KEY") or os.getenv("API_KEY")
        if not api_key:
            raise ValueError(
                "未找到 DASHSCOPE_API_KEY 或 API_KEY 环境变量，请先在 .env 或系统环境中配置后再运行。"
            )
        
        # LangChain 的 DashScopeEmbeddings 会自动从环境变量中读取 key
        os.environ["DASHSCOPE_API_KEY"] = api_key
        
        # 如果文件夹不存在则创建,如果存在则跳过
        os.makedirs(config.persist_directory, exist_ok=True)
        
        # 向量存储的实例 Chroma向量库对象
        self.chroma = Chroma(
            collection_name=config.collection_name,  # 数据库的表名
            embedding_function=DashScopeEmbeddings(model="text-embedding-v4"),
            persist_directory=config.persist_directory,  # 数据库本地存储文件夹
        )
        
        # 文本分割器的对象
        self.spliter = RecursiveCharacterTextSplitter(
            chunk_size=config.chunk_size,  # 分割后的文本段最大长度
            chunk_overlap=config.chunk_overlap,  # 连续文本段之间的字符重叠数量
            separators=config.separators,  # 自然段落划分的符号
            length_function=len,  # 使用Python自带的len函数做长度统计的依据
        )
    
    def _check_tesseract(self):
        """检查Tesseract OCR是否安装并在PATH中"""
        try:
            # 尝试运行tesseract命令
            subprocess.run(['tesseract', '--version'], capture_output=True, check=True)
            return True
        except (subprocess.SubprocessError, FileNotFoundError):
            return False

    def check_md5(self, md5_str):
        """检查传入的md5字符串是否已经被处理过了"""
        if not os.path.exists(config.md5_path):
            return False
        
        with open(config.md5_path, 'r', encoding='utf-8') as f:
            existing_md5s = f.read().splitlines()
        
        return md5_str in existing_md5s

    def save_md5(self, md5_str):
        """将传入的md5字符串,记录到文件内保存"""
        # 确保目录存在
        os.makedirs(os.path.dirname(config.md5_path) if os.path.dirname(config.md5_path) else '.', exist_ok=True)
        
        with open(config.md5_path, 'a', encoding='utf-8') as f:
            f.write(md5_str + '\n')

    def get_string_md5(self, str_data):
        """将传入的字符串转换为md5字符串"""
        md5_hash = hashlib.md5()
        md5_hash.update(str_data.encode('utf-8'))
        return md5_hash.hexdigest()

    def upload_by_str(self, data: str, filename):
        """将传入的字符串,进行向量化,存入向量数据库中"""
        # 先得到传入的字符串的md5值
        md5_hex = self.get_string_md5(data)
        if self.check_md5(md5_hex):
            return "[跳过]内容已经存在知识库中"
        
        # 使用文本分割器分割文本（分割器会根据 chunk_size 自动决定是否分割）
        knowledge_chunks: list[str] = self.spliter.split_text(data)
        
        # 构建元数据
        metadata = {
            "source": filename,
            "create_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "operator": "小曹",
        }
        
        # 内容就加载到向量库中了
        # iterable -> list \ tuple
        self.chroma.add_texts(
            knowledge_chunks,
            metadatas=[metadata for _ in knowledge_chunks],
        )
        
        # 保存MD5值
        self.save_md5(md5_hex)
        return "[成功]内容已经成功载入向量库"
    
    def upload_by_pdf(self, pdf_path: str):
        """将传入的PDF文件,进行文本提取、向量化,存入向量数据库中"""
        # 检查文件是否存在
        if not os.path.exists(pdf_path):
            return "[错误]PDF文件不存在"
        
        # 检查文件扩展名
        if not pdf_path.lower().endswith('.pdf'):
            return "[错误]文件不是PDF格式"
        
        try:
            # 使用PyPDFLoader加载PDF文件
            loader = PyPDFLoader(pdf_path)
            documents = loader.load()
            
            # 提取文本内容
            pdf_text = ""
            for doc in documents:
                pdf_text += doc.page_content
            
            # 计算PDF内容的MD5值
            md5_hex = self.get_string_md5(pdf_text)
            if self.check_md5(md5_hex):
                return "[跳过]PDF内容已经存在知识库中"
            
            # 使用文本分割器分割文本
            knowledge_chunks: list[str] = self.spliter.split_text(pdf_text)
            
            # 构建元数据
            metadata = {
                "source": os.path.basename(pdf_path),
                "create_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "operator": "小曹",
                "file_type": "pdf",
                "page_count": len(documents)
            }
            
            # 将内容加载到向量库中
            self.chroma.add_texts(
                knowledge_chunks,
                metadatas=[metadata for _ in knowledge_chunks],
            )
            
            # 保存MD5值
            self.save_md5(md5_hex)
            return f"[成功]PDF文件已成功载入向量库，共{len(documents)}页"
        except Exception as e:
            return f"[错误]处理PDF文件时出错: {str(e)}"
    
    def upload_by_word(self, word_path: str):
        """将传入的Word文档,进行文本提取、向量化,存入向量数据库中"""
        # 检查文件是否存在
        if not os.path.exists(word_path):
            return "[错误]Word文件不存在"
        
        # 检查文件扩展名
        if not word_path.lower().endswith(('.docx', '.doc')):
            return "[错误]文件不是Word格式"
        
        try:
            # 使用Docx2txtLoader加载Word文件
            loader = Docx2txtLoader(word_path)
            documents = loader.load()
            
            # 提取文本内容
            word_text = ""
            for doc in documents:
                word_text += doc.page_content
            
            # 计算Word内容的MD5值
            md5_hex = self.get_string_md5(word_text)
            if self.check_md5(md5_hex):
                return "[跳过]Word内容已经存在知识库中"
            
            # 使用文本分割器分割文本
            knowledge_chunks: list[str] = self.spliter.split_text(word_text)
            
            # 构建元数据
            metadata = {
                "source": os.path.basename(word_path),
                "create_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "operator": "小曹",
                "file_type": "word",
                "page_count": len(documents)
            }
            
            # 将内容加载到向量库中
            self.chroma.add_texts(
                knowledge_chunks,
                metadatas=[metadata for _ in knowledge_chunks],
            )
            
            # 保存MD5值
            self.save_md5(md5_hex)
            return f"[成功]Word文件已成功载入向量库"
        except Exception as e:
            return f"[错误]处理Word文件时出错: {str(e)}"
    
    def _analyze_image_with_dashscope(self, image_path: str):
        """使用DashScope多模态模型分析图片内容"""
        try:
            # 设置DashScope API URL
            dashscope.base_http_api_url = "https://dashscope.aliyuncs.com/api/v1"
            
            # 检查文件是否存在
            if not os.path.exists(image_path):
                return "图片分析: 文件不存在"
            
            # 构建请求消息 - 使用base64编码的图片
            import base64
            with open(image_path, "rb") as f:
                image_data = f.read()
                base64_image = base64.b64encode(image_data).decode("utf-8")
            
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"image": f"data:image/jpeg;base64,{base64_image}"},
                        {"text": "详细分析图片中的服装，包括类型、颜色、款式、适合的场合等信息。"}
                    ]
                }
            ]
            
            # 调用多模态模型
            response = dashscope.MultiModalConversation.call(
                api_key=os.getenv('DASHSCOPE_API_KEY'),
                model='qwen3.5-plus',
                messages=messages
            )
            
            # 提取分析结果
            if response.status_code == 200:
                content = response.output.choices[0].message.content[0]["text"]
                return f"图片分析: {content}"
            else:
                print(f"DashScope API错误: {response.status_code}, {response.message}")
                return "图片分析: 分析失败"
        except Exception as e:
            print(f"使用DashScope分析图片时出错: {str(e)}")
            import traceback
            traceback.print_exc()
            return "图片分析: 分析失败"
    
    def _recognize_image_content(self, image_path: str):
        """识别图片内容"""
        try:
            # 首先尝试使用简单的特征提取
            return self._extract_image_features(image_path)
        except Exception as e:
            print(f"识别图片内容时出错: {str(e)}")
            return "图片分析: 无法识别内容"
    
    def upload_by_image(self, image_path: str, image_save_path: str = None):
        """将传入的图片文件,进行OCR文本提取、向量化,存入向量数据库中"""
        # 检查文件是否存在
        if not os.path.exists(image_path):
            return "[错误]图片文件不存在"
        
        # 检查文件扩展名
        if not image_path.lower().endswith(('.jpg', '.jpeg', '.png', '.gif')):
            return "[错误]文件不是图片格式"
        
        try:
            # 尝试OCR文本提取
            image_text = ""
            if self._check_tesseract():
                img = Image.open(image_path)
                image_text = pytesseract.image_to_string(img, lang='chi_sim+eng')
            
            # 如果没有提取到文本，使用DashScope多模态模型分析图片
            if not image_text.strip():
                image_text = self._analyze_image_with_dashscope(image_path)
                if image_text == "图片分析: 分析失败":
                    # 即使无法分析，也将图片信息存入知识库
                    image_text = f"图片文件: {os.path.basename(image_path)}"
            
            # 计算图片内容的MD5值
            md5_hex = self.get_string_md5(image_text)
            if self.check_md5(md5_hex):
                return "[跳过]图片内容已经存在知识库中"
            
            # 使用文本分割器分割文本
            knowledge_chunks: list[str] = self.spliter.split_text(image_text)
            
            # 构建元数据
            metadata = {
                "source": os.path.basename(image_path),
                "create_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "operator": "小曹",
                "file_type": "image",
                "ocr_extracted": bool(image_text and not image_text.startswith("服装类型:") and not image_text.startswith("图片文件:"))
            }
            
            # 如果提供了图片保存路径，添加到元数据
            if image_save_path:
                metadata["image_path"] = image_save_path
            
            # 将内容加载到向量库中
            self.chroma.add_texts(
                knowledge_chunks,
                metadatas=[metadata for _ in knowledge_chunks],
            )
            
            # 保存MD5值
            self.save_md5(md5_hex)
            return "[成功]图片文件已成功通过OCR/图像识别并载入向量库"
        except Exception as e:
            return f"[错误]处理图片文件时出错: {str(e)}"
    
    def get_all_sources(self):
        """获取知识库中所有文件来源"""
        try:
            # 查询所有文档的元数据
            all_documents = self.chroma.get()
            metadatas = all_documents.get('metadatas', [])
            
            # 提取唯一的source值
            sources = set()
            for metadata in metadatas:
                if 'source' in metadata:
                    sources.add(metadata['source'])
            
            return list(sources)
        except Exception as e:
            print(f"获取文件来源时出错: {str(e)}")
            return []
    
    def delete_by_source(self, source):
        """根据文件来源删除知识库中的内容"""
        try:
            # 构建删除条件
            where = {"source": source}
            
            # 删除匹配的文档
            self.chroma.delete(where=where)
            
            # 重新加载MD5文件，移除与该源相关的记录（如果有）
            if os.path.exists(config.md5_path):
                with open(config.md5_path, 'r', encoding='utf-8') as f:
                    md5_lines = f.readlines()
                
                # 这里简化处理，实际应该根据源文件内容重新计算MD5并匹配
                # 由于我们没有存储源文件与MD5的对应关系，这里只删除整个MD5文件
                # 更好的做法是修改MD5存储格式，包含源文件信息
                os.remove(config.md5_path)
            
            return f"[成功]已删除来源为 '{source}' 的所有内容"
        except Exception as e:
            return f"[错误]删除内容时出错: {str(e)}"