"""
命令行接口模块
解析命令行参数，提供清晰的用户界面
"""

import argparse
import os
from typing import Dict, Any, Optional

from .exceptions import InvalidArgumentError


class CLI:
    """命令行接口类"""
    
    def __init__(self):
        """初始化命令行解析器"""
        self.parser = self._create_parser()
    
    def _create_parser(self) -> argparse.ArgumentParser:
        """
        创建命令行参数解析器
        
        Returns:
            配置好的ArgumentParser实例
        """
        parser = argparse.ArgumentParser(
            prog='file_processor',
            description='文件批量处理工具 - 支持文件分类、归档、重命名、删除空文件等功能',
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog='''
示例:
  # 分类文件
  python main.py classify --source ./downloads
  
  # 按后缀归档
  python main.py archive --source ./downloads --target ./organized
  
  # 批量重命名
  python main.py rename --source ./photos --pattern "IMG_" --replacement "Vacation_"
  
  # 删除空文件
  python main.py delete-empty --source ./temp --recursive
  
  # 试运行模式（不执行实际操作）
  python main.py classify --source ./downloads --dry-run
  
  # 覆盖已存在的文件
  python main.py classify --source ./downloads --overwrite
            '''
        )
        
        # 全局参数
        parser.add_argument(
            '-c', '--config',
            type=str,
            default=None,
            help='配置文件路径（默认使用当前目录下的config.ini）'
        )
        parser.add_argument(
            '--log-level',
            type=str,
            choices=['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'],
            default=None,
            help='日志级别（覆盖配置文件设置）'
        )
        parser.add_argument(
            '--log-file',
            type=str,
            default=None,
            help='日志文件路径（覆盖配置文件设置）'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            default=False,
            help='试运行模式，只记录日志不执行实际操作'
        )
        parser.add_argument(
            '--no-progress',
            action='store_true',
            default=False,
            help='不显示执行进度条'
        )
        parser.add_argument(
            '-v', '--verbose',
            action='store_true',
            default=False,
            help='详细输出模式（等同于--log-level DEBUG）'
        )
        
        # 子命令
        subparsers = parser.add_subparsers(
            title='可用命令',
            dest='command',
            help='选择要执行的操作'
        )
        
        # 分类命令
        classify_parser = subparsers.add_parser(
            'classify',
            help='按类型分类文件',
            description='根据配置文件中的规则，按文件类型（图片、文档、视频等）分类文件'
        )
        self._add_common_arguments(classify_parser)
        classify_parser.add_argument(
            '--rules',
            type=str,
            default=None,
            help='自定义分类规则，格式为: 目录=后缀1,后缀2; 目录=后缀3'
        )
        classify_parser.add_argument(
            '--overwrite',
            action='store_true',
            default=False,
            help='覆盖已存在的文件（默认不覆盖，自动重命名）'
        )
        
        # 归档命令
        archive_parser = subparsers.add_parser(
            'archive',
            help='按后缀归档文件',
            description='将文件按其后缀名归档到对应目录'
        )
        self._add_common_arguments(archive_parser)
        archive_parser.add_argument(
            '--extensions',
            type=str,
            default=None,
            help='指定要归档的后缀列表，逗号分隔（如: .jpg,.png,.gif）'
        )
        archive_parser.add_argument(
            '--overwrite',
            action='store_true',
            default=False,
            help='覆盖已存在的文件（默认不覆盖，自动重命名）'
        )
        
        # 重命名命令
        rename_parser = subparsers.add_parser(
            'rename',
            help='批量重命名文件',
            description='使用正则表达式批量重命名文件'
        )
        self._add_common_arguments(rename_parser, include_target=False)
        rename_parser.add_argument(
            '-p', '--pattern',
            type=str,
            required=True,
            help='要匹配的正则表达式模式'
        )
        rename_parser.add_argument(
            '-r', '--replacement',
            type=str,
            required=True,
            help='替换字符串'
        )
        rename_parser.add_argument(
            '--recursive',
            action='store_true',
            default=False,
            help='递归处理子目录'
        )
        rename_parser.add_argument(
            '--test',
            action='store_true',
            default=False,
            help='测试模式，只显示将要执行的重命名操作'
        )
        rename_parser.add_argument(
            '--overwrite',
            action='store_true',
            default=False,
            help='覆盖已存在的文件（默认不覆盖，自动重命名）'
        )
        
        # 删除空文件命令
        delete_empty_parser = subparsers.add_parser(
            'delete-empty',
            help='批量删除空文件',
            description='删除大小为0字节的空文件'
        )
        self._add_common_arguments(delete_empty_parser, include_target=False)
        delete_empty_parser.add_argument(
            '--recursive',
            action='store_true',
            default=False,
            help='递归处理子目录'
        )
        
        # 列出文件命令
        list_parser = subparsers.add_parser(
            'list',
            help='列出目录中的文件',
            description='列出指定目录中的文件信息，包括大小、后缀、修改时间等'
        )
        list_parser.add_argument(
            '-s', '--source',
            type=str,
            required=True,
            help='源目录路径'
        )
        list_parser.add_argument(
            '--recursive',
            action='store_true',
            default=False,
            help='递归列出子目录'
        )
        list_parser.add_argument(
            '--format',
            type=str,
            choices=['table', 'json', 'simple'],
            default='table',
            help='输出格式（默认: table）'
        )
        
        return parser
    
    def _add_common_arguments(self, parser: argparse.ArgumentParser, 
                              include_target: bool = True):
        """
        为子命令添加通用参数
        
        Args:
            parser: 子命令解析器
            include_target: 是否包含目标目录参数
        """
        parser.add_argument(
            '-s', '--source',
            type=str,
            required=True,
            help='源目录路径'
        )
        if include_target:
            parser.add_argument(
                '-t', '--target',
                type=str,
                default=None,
                help='目标目录路径（默认与源目录相同）'
            )
    
    def _is_valid_directory(self, path: str) -> Tuple[bool, str]:
        """
        检查路径是否为有效的目录
        
        Args:
            path: 目录路径
            
        Returns:
            (是否有效, 错误信息)
        """
        if not os.path.exists(path):
            return (False, f"目录不存在: {path}")
        if not os.path.isdir(path):
            return (False, f"路径不是目录: {path}")
        return (True, "")
    
    def _validate_rules(self, rules: Dict[str, List[str]]) -> Tuple[bool, str]:
        """
        验证分类规则
        
        Args:
            rules: 分类规则字典
            
        Returns:
            (是否有效, 错误信息)
        """
        if not rules:
            return (False, "分类规则不能为空")
        
        for directory, extensions in rules.items():
            if not directory or not directory.strip():
                return (False, "分类目录名不能为空")
            
            if not extensions or len(extensions) == 0:
                return (False, f"目录 '{directory}' 的后缀列表不能为空")
            
            for ext in extensions:
                if not ext or not ext.strip():
                    return (False, f"目录 '{directory}' 的后缀不能为空")
        
        return (True, "")
    
    def parse_args(self, args: list = None) -> Dict[str, Any]:
        """
        解析命令行参数
        
        Args:
            args: 命令行参数列表（如果为None则使用sys.argv）
            
        Returns:
            解析后的参数字典
            
        Raises:
            InvalidArgumentError: 参数无效
        """
        namespace = self.parser.parse_args(args)
        params = vars(namespace)
        
        # 验证参数
        self._validate_args(params)
        
        # 处理verbose参数
        if params.get('verbose') and not params.get('log_level'):
            params['log_level'] = 'DEBUG'
        
        # 解析自定义规则
        if params.get('rules'):
            params['rules_dict'] = self._parse_rules(params['rules'])
            
            # 验证解析后的规则
            valid, error = self._validate_rules(params['rules_dict'])
            if not valid:
                raise InvalidArgumentError(error)
        
        # 解析后缀列表
        if params.get('extensions'):
            params['extensions_list'] = [ext.strip() for ext in params['extensions'].split(',')]
            
            # 验证后缀列表
            if not params['extensions_list'] or len(params['extensions_list']) == 0:
                raise InvalidArgumentError("后缀列表不能为空")
            
            for ext in params['extensions_list']:
                if not ext or not ext.strip():
                    raise InvalidArgumentError("后缀不能为空")
        
        # 添加show_progress参数（与no-progress相反）
        params['show_progress'] = not params.get('no_progress', False)
        
        return params
    
    def _validate_args(self, params: Dict[str, Any]):
        """
        验证命令行参数
        
        Args:
            params: 参数字典
            
        Raises:
            InvalidArgumentError: 参数无效
        """
        # 检查源目录（如果已提供且存在）
        if 'source' in params and params['source']:
            source = params['source']
            if os.path.exists(source) and not os.path.isdir(source):
                raise InvalidArgumentError(f"源路径不是目录: {source}")
        
        # 检查目标目录（如果已提供且存在）
        if 'target' in params and params['target']:
            target = params['target']
            if os.path.exists(target) and not os.path.isdir(target):
                raise InvalidArgumentError(f"目标路径不是目录: {target}")
            
            # 检查源目录和目标目录是否相同（可能导致问题）
            if 'source' in params and params['source']:
                source_abs = os.path.normpath(os.path.abspath(params['source']))
                target_abs = os.path.normpath(os.path.abspath(target))
                if source_abs == target_abs:
                    # 目标目录与源目录相同，这是允许的（在源目录内分类）
                    pass
        
        # 检查重命名命令的参数
        if params.get('command') == 'rename':
            if not params.get('pattern'):
                raise InvalidArgumentError("重命名命令需要指定--pattern参数")
            if not params.get('replacement'):
                raise InvalidArgumentError("重命名命令需要指定--replacement参数")
            
            # 检查pattern是否为空
            if params.get('pattern').strip() == '':
                raise InvalidArgumentError("匹配模式不能为空")
    
    def _parse_rules(self, rules_str: str) -> Dict[str, list]:
        """
        解析自定义分类规则字符串
        
        Args:
            rules_str: 规则字符串，格式为: 目录=后缀1,后缀2; 目录=后缀3
            
        Returns:
            规则字典
        """
        rules = {}
        rule_parts = rules_str.split(';')
        
        for rule_part in rule_parts:
            rule_part = rule_part.strip()
            if not rule_part:
                continue
            
            if '=' in rule_part:
                directory, extensions = rule_part.split('=', 1)
                directory = directory.strip()
                
                if not directory:
                    continue
                
                ext_list = [ext.strip().lower() for ext in extensions.split(',') if ext.strip()]
                # 确保每个后缀以.开头
                ext_list = [ext if ext.startswith('.') else f'.{ext}' for ext in ext_list]
                
                if ext_list:
                    rules[directory] = ext_list
        
        return rules
    
    def print_help(self):
        """打印帮助信息"""
        self.parser.print_help()
