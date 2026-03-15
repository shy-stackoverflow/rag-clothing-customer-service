@echo off
REM 清空数据库脚本

echo 正在清空数据库...

REM 删除向量数据库目录
if exist "%~dp0chroma_db" (
    echo 删除向量数据库目录...
    rd /s /q "%~dp0chroma_db"
)

REM 删除MD5记录文件
if exist "%~dp0md5.text" (
    echo 删除MD5记录文件...
    del /q "%~dp0md5.text"
)

REM 删除聊天历史目录
if exist "%~dp0chat_history" (
    echo 删除聊天历史目录...
    rd /s /q "%~dp0chat_history"
)

echo 数据库清空完成！
pause