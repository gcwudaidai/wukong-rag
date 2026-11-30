"""L2：本地 Qwen2.5-0.5B-Instruct 六分类器。

零出网：只从本地目录加载；不在 import 时加载模型。
置信度来自六类标签首 token 的 softmax，不依赖模型自报 confidence。
"""

from __future__ import annotations

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path

from app.intent.config import IntentConfig
from app.intent.models import INTENTS, IntentPrediction

logger = logging.getLogger(__name__)

_MODEL_LOCK = threading.RLock() #一把线程锁，防止多个请求同时抢着加载模型、同时跑推理，搞乱
_CLASSIFIER: "LocalIntentClassifier | None" = None #全局单例，这个分类器只创建一份，不用反复加载模型
_EXECUTOR: ThreadPoolExecutor | None = None #线程池，限制推理任务排队，这里后面设置最多同时 1 个推理

_PROMPT_HEAD = """你是客服意图分类器，只输出一个类别名，不要解释。
类别：产品咨询 / 订单物流 / 售后维修 / 退款退货 / 投诉升级 / 其他
示例：
问：这个产品有什么功能？ 答：产品咨询
问：我的订单发货了吗？ 答：订单物流
问：设备坏了能维修吗？ 答：售后维修
问：退款什么时候到账？ 答：退款退货
问：我要投诉客服态度。 答：投诉升级
问：你好，在吗？ 答：其他
"""


class IntentModelError(RuntimeError):
    """L2 不可用或推理失败。"""


class IntentModelTimeout(IntentModelError):
    """L2 单次推理超时。"""


class LocalIntentClassifier:
    def __init__(self, config: IntentConfig):
        self.config = config
        self._tokenizer = None
        self._model = None
        self._label_token_ids: list[int] = []
        self._load_error: str | None = None
        self._load_attempted = False
        self._lock = threading.RLock()

    @property
    def available(self) -> bool:
        #判断这个模型现在能不能正常干活。模型存在、没有加载错误才返回 True。
        return self._model is not None and not self._load_error

    def _load(self) -> None:
        with self._lock:
            if self._model is not None or self._load_attempted:
                if self._load_error:
                    raise IntentModelError(self._load_error)
                return
            self._load_attempted = True
            path = Path(self.config.model_path)
            if not path.exists():
                self._load_error = f"本地意图模型不存在：{path}"
                raise IntentModelError(self._load_error)

            # 必须在 import transformers 前设置，防止任何隐式 Hub 访问。
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
            os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except Exception as exc:  # pragma: no cover - dependency failure
                self._load_error = f"无法导入本地模型依赖：{exc}"
                raise IntentModelError(self._load_error) from exc

            try:
                self._tokenizer = AutoTokenizer.from_pretrained(
                    str(path), local_files_only=True, trust_remote_code=False
                )
                dtype = torch.float32
                self._model = AutoModelForCausalLM.from_pretrained(
                    str(path),
                    local_files_only=True,
                    trust_remote_code=False,
                    dtype=dtype,
                    low_cpu_mem_usage=True,
                )
                device = (self.config.device or "cpu").lower()
                if device == "cuda" and not torch.cuda.is_available():
                    device = "cpu"
                self._model.to(device)
                self._model.eval()
                self._device = device
                self._label_token_ids = [
                    self._first_token_id(item.name) for item in INTENTS
                ]
                logger.info("本地意图模型加载完成：%s（device=%s）", path, device)
            except Exception as exc:
                self._load_error = f"本地意图模型加载失败：{exc}"
                self._model = None
                self._tokenizer = None
                raise IntentModelError(self._load_error) from exc

    def _first_token_id(self, label: str) -> int:
        assert self._tokenizer is not None
        ids = self._tokenizer.encode(label, add_special_tokens=False)
        if not ids:
            raise IntentModelError(f"意图标签无法分词：{label}")
        # 六个中文类别名在 Qwen2.5 中均可单 token 表示；若不是，仍取首 token，
        # 训练/校准报告中必须注明这一近似。
        return int(ids[0])

    def _prompt(self, question: str) -> str:
        q = (question or "").strip()[: self.config.max_input_chars]
        return _PROMPT_HEAD + f"用户：{q}\n答："

    def _infer(self, question: str) -> IntentPrediction:
        self._load()  # 确保模型加载好了（已加载就跳过）
        assert self._model is not None and self._tokenizer is not None  # 断言：模型和分词器必须都在
        import torch  # 局部导入，不在模块顶部导，省得没装依赖就整个模块崩
        started = time.perf_counter()  # 打个计时起点，最后算耗时
        prompt = self._prompt(question)  # 拼提示词：固定头 + 用户问题 + "答："

        inputs = self._tokenizer(
            prompt,
            return_tensors="pt",  # 返回 PyTorch 张量格式
            truncation=True,  # 太长就截断
            max_length=1024,  # 最多 1024 个 token
            add_special_tokens=False,  # 不加特殊符号（提示词里已经写死了格式）
        )
        device = getattr(self, "_device", "cpu")
        inputs = {key: value.to(device) for key, value in inputs.items()}
        with torch.inference_mode(): # 推理模式：不记录梯度，省内存、提速
            outputs = self._model(**inputs)# 模型跑一遍
            logits = outputs.logits[0, -1] # 取第 1 条、最后一个位置的原始分数
            #从模型的几万个分数里获取那 6 个类别的分数，换算成概率、整理成好用的格式，存到 probs
            #logits[self._label_token_ids] —— 真正"获取"的动作
            #torch.softmax(..., dim=0) —— 分数换算成概率
            #.float() —— 转成普通精度
            #.cpu() —— 搬到内存
            probs = torch.softmax(logits[self._label_token_ids], dim=0).float().cpu()

        ranked = sorted(
            (
                (INTENTS[i].id, float(probs[i]))
                for i in range(len(INTENTS))
            ),
            key=lambda item: item[1],  # 按概率排
            reverse=True,  # 从大到小
        )
        elapsed = (time.perf_counter() - started) * 1000   # 耗时换算成毫秒
        return IntentPrediction(
            intent=ranked[0][0],  # 第一名的意图 ID
            confidence=ranked[0][1],  # 第一名的概率 = 置信度
            top2=ranked[:2],  # 前两名（L3 要用它算 top1-top2 间距）
            source="l2",  # 标记来源是 L2 模型
            latency_ms=elapsed,  # 耗时
            model_available=True,  # 这次模型确实干活了
            reason="本地 Qwen2.5-0.5B 六分类",
        )

    def predict(self, question: str) -> IntentPrediction:
        if not (question or "").strip():
            raise IntentModelError("问题为空")
        global _EXECUTOR
        with _MODEL_LOCK:
            if _EXECUTOR is None:
                _EXECUTOR = ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix="intent-l2"
                )
            future = _EXECUTOR.submit(self._infer, question)
        try:
            return future.result(timeout=self.config.model_timeout_ms / 1000)
        except FutureTimeout as exc:
            raise IntentModelTimeout(
                f"L2 推理超过 {self.config.model_timeout_ms}ms"
            ) from exc
        except IntentModelError:
            raise
        except Exception as exc:
            raise IntentModelError(f"L2 推理失败：{exc}") from exc

    def close(self) -> None:
        with self._lock:
            self._model = None
            self._tokenizer = None
            self._label_token_ids = []
            self._load_attempted = False
            self._load_error = None


def get_classifier(config: IntentConfig | None = None) -> LocalIntentClassifier:
    global _CLASSIFIER
    if config is None:
        config = IntentConfig.from_env()
    with _MODEL_LOCK:
        if _CLASSIFIER is None:
            _CLASSIFIER = LocalIntentClassifier(config)
        return _CLASSIFIER


def reset_classifier() -> None:
    """测试/热更新用；关闭模型和线程池。"""
    global _CLASSIFIER, _EXECUTOR
    with _MODEL_LOCK:
        if _CLASSIFIER is not None:
            _CLASSIFIER.close()
        _CLASSIFIER = None
        if _EXECUTOR is not None:
            _EXECUTOR.shutdown(wait=False, cancel_futures=True)
        _EXECUTOR = None
