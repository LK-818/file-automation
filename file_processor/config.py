"""
配置管理模块
负责读取和管理配置文件，提供配置参数访问接口
"""

import os
import configparser
from typing import Dict, List, Any

from .exceptions import ConfigurationError


class ConfigManager:
    """配置管理器类"""
    
    DEFAULT_CONFIG_FILENAME = "config.ini"
    
    def __init__(self, config_path: str = None):
        """
        初始化配置管理器
        
        Args:
            config_path: 配置文件路径，如果为None则使用默认路径
        """
        self.config = configparser.ConfigParser()
        self.config_path = config_path or self._get_default_config_path()
        self._load_config()
    
    def _get_default_config_path(self) -> str:
        """
        获取默认配置文件路径
        
        Returns:
            默认配置文件的绝对路径
        """
        current_dir = os.path.dirname(os.path.abspath(__file__))
        parent_dir = os.path.dirname(current_dir)
        return os.path.join(parent_dir, self.DEFAULT_CONFIG_FILENAME)
    
    def _load_config(self):
        """
        加载配置文件
        
        Raises:
            ConfigurationError: 配置文件不存在或格式错误
        """
        if not os.path.exists(self.config_path):
            raise ConfigurationError(f"配置文件不存在: {self.config_path}")
        
        try:
            self.config.read(self.config_path, encoding='utf-8')
        except Exception as e:
            raise ConfigurationError(f"配置文件格式错误: {str(e)}")
    
    def get(self, section: str, option: str, fallback: Any = None) -> Any:
        """
        获取配置值
        
        Args:
            section: 配置节名称
            option: 配置项名称
            fallback: 当配置项不存在时的默认值
            
        Returns:
            配置项的值
        """
        try:
            return self.config.get(section, option, fallback=fallback)
        except (configparser.NoSectionError, configparser.NoOptionError):
            return fallback
    
    def get_boolean(self, section: str, option: str, fallback: bool = False) -> bool:
        """
        获取布尔类型的配置值
        
        Args:
            section: 配置节名称
            option: 配置项名称
            fallback: 当配置项不存在时的默认值
            
        Returns:
            布尔值
        """
        try:
            return self.config.getboolean(section, option, fallback=fallback)
        except (configparser.NoSectionError, configparser.NoOptionError):
            return fallback
    
    def get_classification_rules(self) -> Dict[str, List[str]]:
        """
        获取文件分类规则
        
        Returns:
            分类规则字典，键为目录名，值为后缀列表
        """
        rules = {}
        if 'classification' in self.config.sections():
            for directory, extensions in self.config.items('classification'):
                # 解析后缀列表
                ext_list = [ext.strip().lower() for ext in extensions.split(',')]
                # 确保每个后缀以.开头
                ext_list = [ext if ext.startswith('.') else f'.{ext}' for ext in ext_list]
                rules[directory] = ext_list
        return rules
    
    def get_log_config(self) -> Dict[str, Any]:
        """
        获取日志配置
        
        Returns:
            日志配置字典
        """
        return {
            'log_level': self.get('DEFAULT', 'log_level', 'INFO'),
            'log_file': self.get('DEFAULT', 'log_file', 'file_processor.log'),
            'dry_run': self.get_boolean('DEFAULT', 'dry_run', False)
        }
