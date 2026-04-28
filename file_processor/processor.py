"""
核心文件处理模块
实现文件分类、归档、重命名、删除空文件等核心功能
"""

import os
import shutil
import re
from typing import Dict, List, Tuple, Optional, Callable
from datetime import datetime

from .logger import Logger
from .exceptions import (
    DirectoryNotFoundError, FileOperationError, 
    InvalidArgumentError, PermissionError
)


class FileProcessor:
    """文件处理器类，实现所有核心文件操作功能"""
    
    def __init__(self, logger: Logger, dry_run: bool = False):
        """
        初始化文件处理器
        
        Args:
            logger: 日志记录器实例
            dry_run: 是否为试运行模式，只记录日志不执行实际操作
        """
        self.logger = logger
        self.dry_run = dry_run
        self.stats = {
            'processed': 0,
            'success': 0,
            'failed': 0,
            'skipped': 0
        }
    
    def _reset_stats(self):
        """重置统计信息"""
        self.stats = {
            'processed': 0,
            'success': 0,
            'failed': 0,
            'skipped': 0
        }
    
    def _ensure_directory_exists(self, directory: str):
        """
        确保目录存在，如果不存在则创建
        
        Args:
            directory: 目录路径
            
        Raises:
            PermissionError: 没有权限创建目录
            FileOperationError: 创建目录失败
        """
        if not os.path.exists(directory):
            try:
                if not self.dry_run:
                    os.makedirs(directory, exist_ok=True)
                self.logger.info(f"创建目录: {directory}")
            except PermissionError:
                raise PermissionError(f"没有权限创建目录: {directory}")
            except Exception as e:
                raise FileOperationError(f"创建目录失败: {directory}, 错误: {str(e)}")
    
    def _move_file(self, source: str, target: str) -> bool:
        """
        移动文件（内部方法）
        
        Args:
            source: 源文件路径
            target: 目标文件路径
            
        Returns:
            操作是否成功
        """
        try:
            if self.dry_run:
                self.logger.log_operation("移动（试运行）", source, target, True)
                return True
            
            # 确保目标目录存在
            target_dir = os.path.dirname(target)
            self._ensure_directory_exists(target_dir)
            
            # 处理文件名冲突
            if os.path.exists(target):
                base, ext = os.path.splitext(target)
                counter = 1
                while os.path.exists(target):
                    target = f"{base}_{counter}{ext}"
                    counter += 1
                self.logger.warning(f"目标文件已存在，重命名为: {target}")
            
            shutil.move(source, target)
            self.logger.log_operation("移动", source, target, True)
            return True
            
        except Exception as e:
            self.logger.log_operation("移动", source, target, False)
            self.logger.error(f"移动文件失败: {str(e)}")
            return False
    
    def classify_files(self, source_dir: str, rules: Dict[str, List[str]], 
                       target_dir: Optional[str] = None) -> Dict:
        """
        根据规则分类文件
        
        Args:
            source_dir: 源目录路径
            rules: 分类规则，键为目录名，值为后缀列表
            target_dir: 目标目录路径，如果为None则使用源目录
            
        Returns:
            操作统计信息
        """
        self._reset_stats()
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(f"源目录不存在: {source_dir}")
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(f"路径不是目录: {source_dir}")
        
        # 设置目标目录
        if target_dir is None:
            target_dir = source_dir
        
        self.logger.info(f"开始分类文件，源目录: {source_dir}")
        self.logger.info(f"分类规则: {rules}")
        
        # 遍历源目录
        for root, dirs, files in os.walk(source_dir):
            # 跳过目标目录（如果目标目录在源目录内）
            if target_dir in root and root != source_dir:
                continue
            
            for filename in files:
                self.stats['processed'] += 1
                source_path = os.path.join(root, filename)
                
                # 获取文件后缀
                _, ext = os.path.splitext(filename)
                ext = ext.lower()
                
                # 查找匹配的分类规则
                matched = False
                for category, extensions in rules.items():
                    if ext in extensions:
                        # 构建目标路径
                        category_dir = os.path.join(target_dir, category)
                        target_path = os.path.join(category_dir, filename)
                        
                        # 移动文件
                        if self._move_file(source_path, target_path):
                            self.stats['success'] += 1
                        else:
                            self.stats['failed'] += 1
                        
                        matched = True
                        break
                
                if not matched:
                    self.stats['skipped'] += 1
                    self.logger.debug(f"跳过未分类文件: {source_path}")
        
        self.logger.log_statistics(self.stats)
        return self.stats.copy()
    
    def archive_by_extension(self, source_dir: str, target_dir: Optional[str] = None,
                              extensions: Optional[List[str]] = None) -> Dict:
        """
        按文件后缀归档
        
        Args:
            source_dir: 源目录路径
            target_dir: 目标目录路径，如果为None则使用源目录
            extensions: 要归档的后缀列表，如果为None则归档所有后缀
            
        Returns:
            操作统计信息
        """
        self._reset_stats()
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(f"源目录不存在: {source_dir}")
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(f"路径不是目录: {source_dir}")
        
        # 设置目标目录
        if target_dir is None:
            target_dir = source_dir
        
        # 处理后缀列表
        if extensions:
            extensions = [ext.lower() if ext.startswith('.') else f'.{ext.lower()}' 
                          for ext in extensions]
        
        self.logger.info(f"开始按后缀归档文件，源目录: {source_dir}")
        if extensions:
            self.logger.info(f"指定归档后缀: {extensions}")
        
        # 遍历源目录
        for root, dirs, files in os.walk(source_dir):
            # 跳过目标目录（如果目标目录在源目录内）
            if target_dir in root and root != source_dir:
                continue
            
            for filename in files:
                self.stats['processed'] += 1
                source_path = os.path.join(root, filename)
                
                # 获取文件后缀
                _, ext = os.path.splitext(filename)
                ext = ext.lower()
                
                # 检查是否需要归档
                if extensions and ext not in extensions:
                    self.stats['skipped'] += 1
                    continue
                
                # 使用后缀名作为目录名（去掉前面的点）
                ext_dir = ext[1:] if ext.startswith('.') else ext
                ext_dir = ext_dir if ext_dir else 'no_extension'
                
                # 构建目标路径
                ext_folder = os.path.join(target_dir, ext_dir)
                target_path = os.path.join(ext_folder, filename)
                
                # 移动文件
                if self._move_file(source_path, target_path):
                    self.stats['success'] += 1
                else:
                    self.stats['failed'] += 1
        
        self.logger.log_statistics(self.stats)
        return self.stats.copy()
    
    def rename_files(self, source_dir: str, pattern: str, replacement: str,
                     recursive: bool = False, test: bool = False) -> Dict:
        """
        批量重命名文件
        
        Args:
            source_dir: 源目录路径
            pattern: 要匹配的正则表达式模式
            replacement: 替换字符串
            recursive: 是否递归处理子目录
            test: 是否为测试模式，只显示将要执行的操作
            
        Returns:
            操作统计信息
        """
        self._reset_stats()
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(f"源目录不存在: {source_dir}")
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(f"路径不是目录: {source_dir}")
        
        # 编译正则表达式
        try:
            regex = re.compile(pattern)
        except re.error as e:
            raise InvalidArgumentError(f"正则表达式错误: {str(e)}")
        
        self.logger.info(f"开始批量重命名文件，源目录: {source_dir}")
        self.logger.info(f"匹配模式: {pattern}")
        self.logger.info(f"替换为: {replacement}")
        
        # 确定是否为试运行模式
        actual_dry_run = self.dry_run or test
        
        # 遍历源目录
        for root, dirs, files in os.walk(source_dir):
            for filename in files:
                # 检查是否匹配
                if not regex.search(filename):
                    continue
                
                self.stats['processed'] += 1
                source_path = os.path.join(root, filename)
                
                # 生成新文件名
                new_filename = regex.sub(replacement, filename)
                
                # 如果文件名没有变化，跳过
                if new_filename == filename:
                    self.stats['skipped'] += 1
                    continue
                
                target_path = os.path.join(root, new_filename)
                
                try:
                    if actual_dry_run:
                        self.logger.log_operation("重命名（试运行）", source_path, target_path, True)
                        self.stats['success'] += 1
                        continue
                    
                    # 检查目标文件是否存在
                    if os.path.exists(target_path):
                        self.logger.warning(f"目标文件已存在，跳过: {target_path}")
                        self.stats['skipped'] += 1
                        continue
                    
                    # 执行重命名
                    os.rename(source_path, target_path)
                    self.logger.log_operation("重命名", source_path, target_path, True)
                    self.stats['success'] += 1
                    
                except Exception as e:
                    self.logger.log_operation("重命名", source_path, target_path, False)
                    self.logger.error(f"重命名文件失败: {str(e)}")
                    self.stats['failed'] += 1
            
            # 如果不是递归模式，只处理顶层目录
            if not recursive:
                break
        
        self.logger.log_statistics(self.stats)
        return self.stats.copy()
    
    def delete_empty_files(self, source_dir: str, recursive: bool = False,
                            dry_run: bool = None) -> Dict:
        """
        批量删除空文件
        
        Args:
            source_dir: 源目录路径
            recursive: 是否递归处理子目录
            dry_run: 是否为试运行模式，覆盖实例的dry_run设置
            
        Returns:
            操作统计信息
        """
        self._reset_stats()
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(f"源目录不存在: {source_dir}")
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(f"路径不是目录: {source_dir}")
        
        # 确定实际的试运行模式
        actual_dry_run = dry_run if dry_run is not None else self.dry_run
        
        self.logger.info(f"开始删除空文件，源目录: {source_dir}")
        self.logger.info(f"递归模式: {'是' if recursive else '否'}")
        
        # 遍历源目录
        for root, dirs, files in os.walk(source_dir):
            for filename in files:
                self.stats['processed'] += 1
                file_path = os.path.join(root, filename)
                
                try:
                    # 检查文件大小
                    file_size = os.path.getsize(file_path)
                    
                    if file_size == 0:
                        if actual_dry_run:
                            self.logger.log_operation("删除空文件（试运行）", file_path, None, True)
                            self.stats['success'] += 1
                            continue
                        
                        # 删除空文件
                        os.remove(file_path)
                        self.logger.log_operation("删除空文件", file_path, None, True)
                        self.stats['success'] += 1
                    else:
                        self.stats['skipped'] += 1
                        self.logger.debug(f"跳过非空文件: {file_path} (大小: {file_size}字节)")
                        
                except Exception as e:
                    self.logger.log_operation("删除空文件", file_path, None, False)
                    self.logger.error(f"删除文件失败: {str(e)}")
                    self.stats['failed'] += 1
            
            # 如果不是递归模式，只处理顶层目录
            if not recursive:
                break
        
        self.logger.log_statistics(self.stats)
        return self.stats.copy()
    
    def list_directory(self, source_dir: str, recursive: bool = False) -> List[Dict]:
        """
        列出目录中的文件信息
        
        Args:
            source_dir: 源目录路径
            recursive: 是否递归列出子目录
            
        Returns:
            文件信息列表
        """
        files_info = []
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(f"源目录不存在: {source_dir}")
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(f"路径不是目录: {source_dir}")
        
        self.logger.info(f"列出目录内容: {source_dir}")
        
        # 遍历源目录
        for root, dirs, files in os.walk(source_dir):
            for filename in files:
                file_path = os.path.join(root, filename)
                
                try:
                    # 获取文件信息
                    stat_info = os.stat(file_path)
                    file_info = {
                        'name': filename,
                        'path': file_path,
                        'size': stat_info.st_size,
                        'extension': os.path.splitext(filename)[1].lower(),
                        'modified_time': datetime.fromtimestamp(stat_info.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
                    }
                    files_info.append(file_info)
                    
                except Exception as e:
                    self.logger.error(f"获取文件信息失败: {file_path}, 错误: {str(e)}")
            
            # 如果不是递归模式，只处理顶层目录
            if not recursive:
                break
        
        self.logger.info(f"共找到 {len(files_info)} 个文件")
        return files_info
