"""
基于Streamlit完成WEB网页上传服务
pip install streamlit
"""

import streamlit as st
import time
import os
from knowledge_base import KnowledgeBaseService
import config_data as config

# 添加网页标题
st.title("知识库更新服务")

# 初始化知识库服务
if 'kb_service' not in st.session_state:
    st.session_state.kb_service = KnowledgeBaseService()

# 确保图片存储目录存在
os.makedirs(config.image_storage_path, exist_ok=True)

# 选项卡
option = st.sidebar.selectbox(
    '选择操作',
    ['上传文件', '删除文件']
)

if option == '上传文件':
    # 文件上传器，支持单个文件或文件夹
    uploader_file = st.file_uploader(
        label="请上传TXT、PDF、Word、图片文件或文件夹",
        type=['txt', 'pdf', 'docx', 'doc', 'jpg', 'jpeg', 'png', 'gif'],
        accept_multiple_files=True,
        # True表示接受多个文件的上传，包括文件夹
        help="可以选择单个文件或整个文件夹，单个文件大小建议不超过10MB",
        key="file_uploader"
    )

    if uploader_file is not None:
        # 检查是否上传了多个文件（可能是文件夹）
        if isinstance(uploader_file, list):
            # 文件夹上传
            st.subheader("文件夹上传")
            st.write(f"共上传了 {len(uploader_file)} 个文件")
            
            # 检查文件大小
            total_size = sum(file.size for file in uploader_file)
            if total_size > 50 * 1024 * 1024:  # 50MB限制
                st.error("上传的文件夹过大，请减少文件数量或大小后重试")
            else:
                # 显示文件列表
                with st.expander("文件列表"):
                    for file in uploader_file:
                        file_size = file.size / 1024  # KB
                        st.write(f"- {file.name} ({file_size:.2f} KB)")
                
                # 上传按钮
                if st.button("上传整个文件夹到知识库"):
                    # 在spinner内的代码执行过程中,会有一个转圈动画
                    with st.spinner("正在处理文件夹..."):
                        results = []
                        for file in uploader_file:
                            file_name = file.name
                            try:
                                # 检查单个文件大小
                                if file.size > 10 * 1024 * 1024:  # 10MB限制
                                    result = f"[跳过]文件过大: {file_name}（单个文件大小不能超过10MB）"
                                else:
                                    # 根据文件类型处理
                                    if file_name.lower().endswith('.txt'):
                                        # 处理TXT文件
                                        text = file.getvalue().decode("utf-8")
                                        result = st.session_state.kb_service.upload_by_str(text, file_name)
                                    elif file_name.lower().endswith('.pdf'):
                                        # 处理PDF文件
                                        import tempfile
                                        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as temp_file:
                                            temp_file.write(file.getvalue())
                                            temp_pdf_path = temp_file.name
                                        try:
                                            result = st.session_state.kb_service.upload_by_pdf(temp_pdf_path)
                                        finally:
                                            if os.path.exists(temp_pdf_path):
                                                os.unlink(temp_pdf_path)
                                    elif file_name.lower().endswith(('.docx', '.doc')):
                                        # 处理Word文档
                                        import tempfile
                                        suffix = '.docx' if file_name.lower().endswith('.docx') else '.doc'
                                        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
                                            temp_file.write(file.getvalue())
                                            temp_word_path = temp_file.name
                                        try:
                                            result = st.session_state.kb_service.upload_by_word(temp_word_path)
                                        finally:
                                            if os.path.exists(temp_word_path):
                                                os.unlink(temp_word_path)
                                    elif file_name.lower().endswith(('.jpg', '.jpeg', '.png', '.gif')):
                                        # 处理图片文件
                                        import tempfile
                                        suffix = os.path.splitext(file_name)[1]
                                        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
                                            temp_file.write(file.getvalue())
                                            temp_image_path = temp_file.name
                                        try:
                                            # 保存原始图片到image_storage目录
                                            image_save_path = os.path.join(config.image_storage_path, file_name)
                                            with open(image_save_path, 'wb') as f:
                                                f.write(file.getvalue())
                                            result = st.session_state.kb_service.upload_by_image(temp_image_path, image_save_path)
                                        finally:
                                            if os.path.exists(temp_image_path):
                                                os.unlink(temp_image_path)
                                    else:
                                        result = f"[跳过]不支持的文件类型: {file_name}"
                            except Exception as e:
                                result = f"[错误]处理文件 {file_name} 时出错: {str(e)}"
                            results.append(result)
                        
                        # 显示处理结果
                        st.success("文件夹处理完成！")
                        with st.expander("处理结果"):
                            for result in results:
                                st.write(result)
        else:
            # 单个文件上传
            # 提取文件的信息
            file_name = uploader_file.name
            file_type = uploader_file.type
            file_size = uploader_file.size / 1024  # KB
            
            # 检查文件大小
            if uploader_file.size > 10 * 1024 * 1024:  # 10MB限制
                st.error("文件过大，请上传小于10MB的文件")
            else:
                st.subheader(f"文件名: {file_name}")
                st.write(f"格式: {file_type} | 大小: {file_size:.2f} KB")
                
                # 根据文件类型处理
                if file_name.lower().endswith('.txt'):
                    # 处理TXT文件
                    try:
                        text = uploader_file.getvalue().decode("utf-8")
                        
                        # 显示文件内容预览
                        with st.expander("文件内容预览"):
                            st.text(text[:1000] + "..." if len(text) > 1000 else text)
                        
                        # 上传按钮
                        if st.button("上传到知识库"):
                            # 在spinner内的代码执行过程中,会有一个转圈动画
                            with st.spinner("正在处理文件..."):
                                time.sleep(1)  # 模拟等待效果
                                result = st.session_state.kb_service.upload_by_str(text, file_name)
                                st.success(result)
                    except Exception as e:
                        st.error(f"读取文件时出错: {str(e)}")
                elif file_name.lower().endswith('.pdf'):
                    # 处理PDF文件
                    # 显示PDF文件信息
                    with st.expander("文件信息"):
                        st.write("PDF文件将被提取文本后上传到知识库")
                    
                    # 上传按钮
                    if st.button("上传到知识库"):
                        # 在spinner内的代码执行过程中,会有一个转圈动画
                        with st.spinner("正在处理PDF文件..."):
                            try:
                                # 保存临时PDF文件
                                import tempfile
                                with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as temp_file:
                                    temp_file.write(uploader_file.getvalue())
                                    temp_pdf_path = temp_file.name
                                
                                try:
                                    # 调用PDF上传方法
                                    result = st.session_state.kb_service.upload_by_pdf(temp_pdf_path)
                                    st.success(result)
                                finally:
                                    # 清理临时文件
                                    if os.path.exists(temp_pdf_path):
                                        os.unlink(temp_pdf_path)
                            except Exception as e:
                                st.error(f"处理PDF文件时出错: {str(e)}")
                elif file_name.lower().endswith(('.docx', '.doc')):
                    # 处理Word文档
                    # 显示Word文档信息
                    with st.expander("文件信息"):
                        st.write("Word文档将被提取文本后上传到知识库")
                    
                    # 上传按钮
                    if st.button("上传到知识库"):
                        # 在spinner内的代码执行过程中,会有一个转圈动画
                        with st.spinner("正在处理Word文档..."):
                            try:
                                # 保存临时Word文件
                                import tempfile
                                suffix = '.docx' if file_name.lower().endswith('.docx') else '.doc'
                                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
                                    temp_file.write(uploader_file.getvalue())
                                    temp_word_path = temp_file.name
                                
                                try:
                                    # 调用Word上传方法
                                    result = st.session_state.kb_service.upload_by_word(temp_word_path)
                                    st.success(result)
                                finally:
                                    # 清理临时文件
                                    if os.path.exists(temp_word_path):
                                        os.unlink(temp_word_path)
                            except Exception as e:
                                st.error(f"处理Word文档时出错: {str(e)}")
                elif file_name.lower().endswith(('.jpg', '.jpeg', '.png', '.gif')):
                    # 处理图片文件
                    # 显示图片预览
                    with st.expander("图片预览"):
                        try:
                            st.image(uploader_file, caption=file_name, width=300)
                            st.write("图片将通过OCR提取文本后上传到知识库")
                        except Exception as e:
                            st.error(f"显示图片时出错: {str(e)}")
                    
                    # 上传按钮
                    if st.button("上传到知识库"):
                        # 在spinner内的代码执行过程中,会有一个转圈动画
                        with st.spinner("正在处理图片文件..."):
                            try:
                                # 保存临时图片文件
                                import tempfile
                                suffix = os.path.splitext(file_name)[1]
                                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
                                    temp_file.write(uploader_file.getvalue())
                                    temp_image_path = temp_file.name
                                
                                try:
                                    # 保存原始图片到image_storage目录
                                    image_save_path = os.path.join(config.image_storage_path, file_name)
                                    with open(image_save_path, 'wb') as f:
                                        f.write(uploader_file.getvalue())
                                    
                                    # 调用图片上传方法，传递保存路径
                                    result = st.session_state.kb_service.upload_by_image(temp_image_path, image_save_path)
                                    st.success(result)
                                finally:
                                    # 清理临时文件
                                    if os.path.exists(temp_image_path):
                                        os.unlink(temp_image_path)
                            except Exception as e:
                                st.error(f"处理图片文件时出错: {str(e)}")
elif option == '删除文件':
    st.subheader("删除知识库文件")

    # 获取所有文件来源
    sources = st.session_state.kb_service.get_all_sources()

    if sources:
        # 选择要删除的文件
        selected_source = st.selectbox(
            '选择要删除的文件',
            sources
        )

        # 删除按钮
        if st.button("删除选中文件"):
            with st.spinner("正在删除文件..."):
                result = st.session_state.kb_service.delete_by_source(selected_source)
                st.success(result)
                # 重新加载页面以更新文件列表
                st.rerun()
    else:
        st.info("知识库中暂无文件")