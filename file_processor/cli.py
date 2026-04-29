"""
命令行接口模块
解析命令行参数，提供清晰的用户界面
"""

import argparse
import os
import sys
from typing import Dict, Any, Optional, List, Tuple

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
  
  # 启用幂等控制（避免重复处理）
  python main.py classify --source ./downloads --idempotent
  
  # 交互式确认模式
  python main.py delete-empty --source ./temp --confirm
  
  # 强制运行（跳过幂等检查）
  python main.py classify --source ./downloads --force
  
  # 清除幂等状态
  python main.py clear-state --source ./downloads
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
            '--idempotent',
            action='store_true',
            default=False,
            help='启用幂等控制，记录已处理文件，避免重复处理'
        )
        parser.add_argument(
            '--idempotent-dir',
            type=str,
            default=None,
            help='幂等状态文件存储目录（默认使用源目录）'
        )
        parser.add_argument(
            '--force',
            action='store_true',
            default=False,
            help='强制运行，跳过幂等检查（即使已处理过也会重新处理）'
        )
        parser.add_argument(
            '--confirm',
            action='store_true',
            default=False,
            help='交互式确认模式，执行操作前需要用户确认'
        )
        parser.add_argument(
            '--retry-count',
            type=int,
            default=3,
            help='失败重试次数（默认: 3）'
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
        
        # 清除幂等状态命令
        clear_state_parser = subparsers.add_parser(
            'clear-state',
            help='清除幂等状态文件',
            description='清除指定目录的幂等状态记录，下次运行将重新处理所有文件'
        )
        clear_state_parser.add_argument(
            '-s', '--source',
            type=str,
            required=True,
            help='源目录路径（幂等状态文件存储位置）'
        )
        clear_state_parser.add_argument(
            '--idempotent-dir',
            type=str,
            default=None,
            help='幂等状态文件存储目录（默认使用源目录）'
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
    
    def _validate_retry_count(self, count: int) -> Tuple[bool, str]:
        """
        验证重试次数
        
        Args:
            count: 重试次数
            
        Returns:
            (是否有效, 错误信息)
        """
        if count < 0:
            return (False, "重试次数不能为负数")
        if count > 100:
            return (False, "重试次数不能超过100")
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
        
        # 验证重试次数
        retry_count = params.get('retry_count', 3)
        valid, error = self._validate_retry_count(retry_count)
        if not valid:
            raise InvalidArgumentError(error)
        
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
                raise InvalidArgumentError(
                    message=f"源路径不是目录: {source}",
                    suggestion="请提供有效的目录路径"
                )
        
        # 检查幂等目录（如果已提供且存在）
        if 'idempotent_dir' in params and params['idempotent_dir']:
            idempotent_dir = params['idempotent_dir']
            if os.path.exists(idempotent_dir) and not os.path.isdir(idempotent_dir):
                raise InvalidArgumentError(
                    message=f"幂等状态目录不是目录: {idempotent_dir}",
                    suggestion="请提供有效的目录路径"
                )
        
        # 检查目标目录（如果已提供且存在）
        if 'target' in params and params['target']:
            target = params['target']
            if os.path.exists(target) and not os.path.isdir(target):
                raise InvalidArgumentError(
                    message=f"目标路径不是目录: {target}",
                    suggestion="请提供有效的目录路径"
                )
        
        # 检查重命名命令的参数
        if params.get('command') == 'rename':
            if not params.get('pattern'):
                raise InvalidArgumentError(
                    message="重命名命令需要指定--pattern参数",
                    suggestion="使用 --help 查看帮助信息"
                )
            if not params.get('replacement'):
                raise InvalidArgumentError(
                    message="重命名命令需要指定--replacement参数",
                    suggestion="使用 --help 查看帮助信息"
                )
            
            # 检查pattern是否为空
            if params.get('pattern').strip() == '':
                raise InvalidArgumentError(
                    message="匹配模式不能为空",
                    suggestion="请提供有效的正则表达式模式"
                )
        
        # 检查force和idempotent不能同时使用
        if params.get('force') and params.get('idempotent'):
            self.logger.warning("警告: --force 和 --idempotent 同时使用时，--force 将优先（跳过幂等检查）")
    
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
