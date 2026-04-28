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
        
        # 解析后缀列表
        if params.get('extensions'):
            params['extensions_list'] = [ext.strip() for ext in params['extensions'].split(',')]
        
        return params
    
    def _validate_args(self, params: Dict[str, Any]):
        """
        验证命令行参数
        
        Args:
            params: 参数字典
            
        Raises:
            InvalidArgumentError: 参数无效
        """
        # 检查源目录是否存在（只在必要时）
        if 'source' in params and params['source']:
            if not os.path.exists(params['source']):
                # 这里不立即抛出错误，因为可能是试运行
                pass
            elif not os.path.isdir(params['source']):
                raise InvalidArgumentError(f"源路径不是目录: {params['source']}")
        
        # 检查重命名命令的参数
        if params.get('command') == 'rename':
            if not params.get('pattern'):
                raise InvalidArgumentError("重命名命令需要指定--pattern参数")
            if not params.get('replacement'):
                raise InvalidArgumentError("重命名命令需要指定--replacement参数")
    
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
                ext_list = [ext.strip().lower() for ext in extensions.split(',')]
                # 确保每个后缀以.开头
                ext_list = [ext if ext.startswith('.') else f'.{ext}' for ext in ext_list]
                rules[directory] = ext_list
        
        return rules
    
    def print_help(self):
        """打印帮助信息"""
        self.parser.print_help()
