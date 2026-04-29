"""
幂等控制模块
用于记录已处理的文件，避免重复处理，确保操作的幂等性
"""

import os
import json
import hashlib
from typing import Dict, List, Optional, Set
from datetime import datetime
from pathlib import Path

from .logger import Logger
from .exceptions import IdempotentCheckError, FileOperationError


class FileState:
    """文件状态记录"""
    
    def __init__(self, filepath: str, operation: str, timestamp: float = None):
        """
        初始化文件状态记录
        
        Args:
            filepath: 文件路径
            operation: 执行的操作类型
            timestamp: 处理时间戳
        """
        self.filepath = os.path.normpath(os.path.abspath(filepath))
        self.operation = operation
        self.timestamp = timestamp or datetime.now().timestamp()
        self.file_hash = self._calculate_file_hash()
        self.file_size = self._get_file_size()
    
    def _calculate_file_hash(self) -> Optional[str]:
        """
        计算文件哈希值（用于检测文件是否被修改）
        
        Returns:
            文件哈希值，如果文件不存在则返回None
        """
        if not os.path.exists(self.filepath) or not os.path.isfile(self.filepath):
            return None
        
        try:
            hasher = hashlib.md5()
            with open(self.filepath, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except Exception:
            return None
    
    def _get_file_size(self) -> Optional[int]:
        """
        获取文件大小
        
        Returns:
            文件大小，如果文件不存在则返回None
        """
        if not os.path.exists(self.filepath) or not os.path.isfile(self.filepath):
            return None
        try:
            return os.path.getsize(self.filepath)
        except Exception:
            return None
    
    def to_dict(self) -> Dict:
        """
        转换为字典格式
        
        Returns:
            字典表示
        """
        return {
            'filepath': self.filepath,
            'operation': self.operation,
            'timestamp': self.timestamp,
            'file_hash': self.file_hash,
            'file_size': self.file_size
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'FileState':
        """
        从字典创建FileState实例
        
        Args:
            data: 字典数据
            
        Returns:
            FileState实例
        """
        instance = cls(
            filepath=data['filepath'],
            operation=data['operation'],
            timestamp=data.get('timestamp')
        )
        instance.file_hash = data.get('file_hash')
        instance.file_size = data.get('file_size')
        return instance
    
    def has_changed(self) -> bool:
        """
        检查文件是否已被修改（与记录时的状态比较）
        
        Returns:
            文件是否已被修改
        """
        current_hash = self._calculate_file_hash()
        current_size = self._get_file_size()
        
        # 如果文件不存在了，认为已改变
        if current_hash is None or current_size is None:
            return True
        
        # 如果哈希值相同，认为未改变
        if self.file_hash == current_hash:
            return False
        
        # 哈希值不同，检查大小作为辅助判断
        if self.file_size != current_size:
            return True
        
        # 大小相同但哈希不同（可能的哈希冲突），认为已改变
        return True


class IdempotentManager:
    """幂等管理器"""
    
    STATE_FILE_NAME = ".file_processor_state"
    
    def __init__(self, working_dir: str, logger: Logger, enabled: bool = True, force: bool = False):
        """
        初始化幂等管理器
        
        Args:
            working_dir: 工作目录（状态文件存储位置）
            logger: 日志记录器
            enabled: 是否启用幂等控制
            force: 是否强制运行（跳过幂等检查）
        """
        self.working_dir = os.path.normpath(os.path.abspath(working_dir))
        self.logger = logger
        self.enabled = enabled
        self.force = force
        
        # 状态文件路径
        self.state_file = os.path.join(self.working_dir, self.STATE_FILE_NAME)
        
        # 已处理文件记录
        self.processed_files: Dict[str, FileState] = {}
        
        # 加载现有状态
        if self.enabled and not self.force:
            self._load_state()
    
    def _load_state(self):
        """
        加载已保存的状态
        
        Raises:
            IdempotentCheckError: 状态文件损坏
        """
        if not os.path.exists(self.state_file):
            self.logger.debug("状态文件不存在，将创建新的状态记录")
            return
        
        try:
            with open(self.state_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # 解析文件状态记录
            if 'processed_files' in data:
                for filepath, state_data in data['processed_files'].items():
                    try:
                        self.processed_files[filepath] = FileState.from_dict(state_data)
                    except Exception as e:
                        self.logger.warning(f"解析文件状态记录失败: {filepath}。错误: {e}")
            
            self.logger.info(f"已加载 {len(self.processed_files)} 条已处理文件记录")
            
        except json.JSONDecodeError as e:
            if not self.force:
                raise IdempotentCheckError(
                    f"状态文件格式错误: {self.state_file}",
                    "状态文件可能已损坏，如需强制运行请使用 --force 参数"
                )
            else:
                self.logger.warning(f"状态文件格式错误，将忽略现有状态: {e}")
                self.processed_files = {}
        except Exception as e:
            if not self.force:
                raise IdempotentCheckError(
                    f"无法加载状态文件: {self.state_file}",
                    f"错误详情: {str(e)}"
                )
            else:
                self.logger.warning(f"无法加载状态文件，将忽略现有状态: {e}")
                self.processed_files = {}
    
    def _save_state(self):
        """
        保存当前状态
        
        Raises:
            FileOperationError: 保存失败
        """
        try:
            # 确保目录存在
            os.makedirs(self.working_dir, exist_ok=True)
            
            # 准备数据
            data = {
                'version': '1.0',
                'last_updated': datetime.now().isoformat(),
                'working_dir': self.working_dir,
                'processed_files': {
                    filepath: state.to_dict()
                    for filepath, state in self.processed_files.items()
                }
            }
            
            # 写入文件（使用原子写入）
            temp_file = self.state_file + '.tmp'
            with open(temp_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            # 原子替换
            if os.path.exists(self.state_file):
                os.replace(temp_file, self.state_file)
            else:
                os.rename(temp_file, self.state_file)
            
            self.logger.debug(f"状态已保存到: {self.state_file}")
            
        except Exception as e:
            # 清理临时文件
            temp_file = self.state_file + '.tmp'
            if os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except Exception:
                    pass
            
            raise FileOperationError(
                operation="保存状态文件",
                path=self.state_file,
                detail=str(e)
            )
    
    def is_processed(self, filepath: str, operation: str = None) -> bool:
        """
        检查文件是否已被处理
        
        Args:
            filepath: 文件路径
            operation: 操作类型（可选，为None时不检查操作类型）
            
        Returns:
            文件是否已处理
        """
        if not self.enabled or self.force:
            return False
        
        # 规范化路径
        normalized_path = os.path.normpath(os.path.abspath(filepath))
        
        if normalized_path not in self.processed_files:
            return False
        
        state = self.processed_files[normalized_path]
        
        # 检查操作类型
        if operation is not None and state.operation != operation:
            return False
        
        # 检查文件是否被修改
        if state.has_changed():
            self.logger.debug(f"文件已被修改，需要重新处理: {filepath}")
            return False
        
        return True
    
    def mark_processed(self, filepath: str, operation: str, save_immediately: bool = False):
        """
        标记文件为已处理
        
        Args:
            filepath: 文件路径
            operation: 操作类型
            save_immediately: 是否立即保存状态
        """
        if not self.enabled:
            return
        
        # 规范化路径
        normalized_path = os.path.normpath(os.path.abspath(filepath))
        
        # 创建状态记录
        self.processed_files[normalized_path] = FileState(normalized_path, operation)
        
        self.logger.debug(f"标记文件为已处理: {filepath} ({operation})")
        
        # 立即保存
        if save_immediately:
            self._save_state()
    
    def batch_mark_processed(self, filepaths: List[str], operation: str):
        """
        批量标记文件为已处理
        
        Args:
            filepaths: 文件路径列表
            operation: 操作类型
        """
        if not self.enabled:
            return
        
        for filepath in filepaths:
            normalized_path = os.path.normpath(os.path.abspath(filepath))
            self.processed_files[normalized_path] = FileState(normalized_path, operation)
        
        # 保存状态
        self._save_state()
        self.logger.info(f"已批量标记 {len(filepaths)} 个文件为已处理")
    
    def clear_state(self):
        """
        清除所有状态记录
        """
        self.processed_files = {}
        
        # 删除状态文件
        if os.path.exists(self.state_file):
            try:
                os.remove(self.state_file)
                self.logger.info(f"已清除状态记录: {self.state_file}")
            except Exception as e:
                self.logger.warning(f"无法删除状态文件: {e}")
    
    def get_processed_count(self) -> int:
        """
        获取已处理文件数量
        
        Returns:
            已处理文件数量
        """
        return len(self.processed_files)
    
    def get_state_summary(self) -> Dict:
        """
        获取状态摘要
        
        Returns:
            状态摘要字典
        """
        if not self.enabled:
            return {'enabled': False}
        
        # 按操作类型统计
        operation_counts = {}
        for state in self.processed_files.values():
            op = state.operation
            operation_counts[op] = operation_counts.get(op, 0) + 1
        
        return {
            'enabled': True,
            'force_mode': self.force,
            'state_file': self.state_file,
            'total_processed': len(self.processed_files),
            'operation_counts': operation_counts
        }
    
    def save(self):
        """
        保存当前状态（手动调用）
        """
        if self.enabled:
            self._save_state()
