"""出行和公共支付工具的声明助手。参数字典同时保存单位、枚举及可回放示例。"""

from copy import deepcopy
from .spec import Tool
from .ticket_fields import describe
from .ticket_handoffs import TRAVEL_NEXT, UTILITY_NEXT


class Registry:
    def __init__(self, service, params):
        self.service = service
        self.params = params
        self.tools = []
        self.sources = []
        self.permission = ""
        self.handoff = ""
        self.fallback = ""
        self.context = ""

    def group(self, context, sources, handoff, fallback, permission):
        self.context = context
        self.sources = sources
        self.handoff = handoff
        self.fallback = fallback
        self.permission = permission

    def add(self, slug, title, utterance, inputs, output, description, compute, *, examples=None, handoff=None,
            optional=()):
        keys = inputs.split()
        sample = {k: deepcopy(self.params[k][0]) for k in keys if k not in optional}
        sample.update(examples or {})
        input_schema = {}
        for key in keys:
            value, label, *constraints = self.params[key]
            input_schema[key] = {**describe(value, label, self.params), **(constraints[0] if constraints else {})}
            if key in optional:
                input_schema[key]["optional"] = True
            if isinstance(value, str):
                input_schema[key].setdefault("minLength", 1)
                input_schema[key].setdefault("maxLength", 200)

        def run(arguments):
            result = compute(**arguments)
            return {output: result} if output else result

        preview = run(deepcopy(sample))
        if output:
            outputs = {output: describe(preview[output], description, self.params)}
        else:
            outputs = {key: describe(value, description[key], self.params) for key, value in preview.items()}
        self.tools.append(
            Tool(
                name=self.service + "." + slug,
                title=title,
                purpose=title + "，" + (description if output else "供下一步逐项核对。"),
                trigger=self.context + "；需要" + title + "时。",
                utterance=utterance,
                inputs=input_schema,
                outputs=outputs,
                example=sample,
                run=run,
                sources=list(self.sources),
                handoff=handoff
                or (TRAVEL_NEXT if self.service == "travel" else UTILITY_NEXT).get(slug, self.handoff),
                permission=self.permission,
                fallback=self.fallback,
            )
        )
