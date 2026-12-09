"""请求数据模型与校验规则。"""

import re

from pydantic import BaseModel, Field, field_validator


class AdminLogin(BaseModel):
    """管理员登录请求"""

    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("*", mode="before")
    @classmethod
    def strip_string(cls, value):
        return value.strip() if isinstance(value, str) else value


class AdminPasswordChange(BaseModel):
    """修改管理员密码请求"""

    old_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class ApplicationCreate(BaseModel):
    """工号申请表单提交数据"""

    name: str = Field(..., min_length=1, max_length=32, description="姓名")
    gender: str = Field(..., min_length=1, max_length=10, description="性别")
    id_card: str = Field("", max_length=32, description="身份证号")
    department: str = Field(..., min_length=1, max_length=64, description="申请科室")
    position: str = Field(..., min_length=1, max_length=64, description="岗位/职务")
    title: str = Field("", max_length=64, description="职称")
    education: str = Field("", max_length=32, description="学历")
    phone: str = Field(..., min_length=11, max_length=11, description="11 位数字联系电话")
    email: str = Field("", max_length=128, description="电子邮箱")
    hire_date: str = Field("", max_length=32, description="入职日期")
    license_no: str = Field("", max_length=64, description="执业证书编号")
    sign_date: str = Field(..., min_length=8, max_length=32, description="签署日期")
    applicant_signature: str = Field("", description="申请人签名图片（base64 data URL）")

    @field_validator("*", mode="before")
    @classmethod
    def strip_string(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value):
        if not re.fullmatch(r"\d{11}", value):
            raise ValueError("联系电话必须为 11 位数字")
        return value

    @field_validator("sign_date")
    @classmethod
    def validate_sign_date(cls, value):
        if len(value) < 8 or value[4:5] != "-" or value[7:8] != "-":
            raise ValueError("签署日期格式应为 YYYY-MM-DD")
        return value


class ApplicationOut(BaseModel):
    """工号申请记录输出结构（仅作文档与类型参考，接口直接返回字典）。"""

    id: int
    app_no: str
    name: str
    gender: str
    id_card: str
    department: str
    position: str
    title: str
    education: str
    phone: str
    email: str
    hire_date: str
    license_no: str
    sign_date: str
    status: str
    pdf_path: str
    created_at: str
    pdf_url: str
    has_applicant_signature: bool
    has_dept_signature: bool


class EventCreate(BaseModel):
    """事件单申请表单提交数据"""

    name: str = Field(..., min_length=1, max_length=32, description="申请人姓名")
    phone: str = Field(..., min_length=11, max_length=11, description="11 位数字联系电话")
    department: str = Field(..., min_length=1, max_length=64, description="申请科室")
    apply_date: str = Field(..., min_length=8, max_length=32, description="申请日期")
    remark: str = Field(..., min_length=1, max_length=2000, description="备注说明")
    applicant_signature: str = Field(..., description="申请人签名图片（base64 data URL）")

    @field_validator("*", mode="before")
    @classmethod
    def strip_string(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value):
        if not re.fullmatch(r"\d{11}", value):
            raise ValueError("联系电话必须为 11 位数字")
        return value

    @field_validator("apply_date")
    @classmethod
    def validate_apply_date(cls, value):
        if len(value) < 8 or value[4:5] != "-" or value[7:8] != "-":
            raise ValueError("申请日期格式应为 YYYY-MM-DD")
        return value


class ReviewAction(BaseModel):
    """审核动作请求：通过或退回，均需对应层级的签名。"""

    action: str = Field(..., description="审核动作：approve通过 / return退回")
    signature: str = Field("", description="审核人签名图片（base64 data URL）")
    note: str = Field("", max_length=500, description="审核意见")

    @field_validator("action")
    @classmethod
    def validate_action(cls, value):
        if value not in ("approve", "return"):
            raise ValueError("审核动作只能是 approve 或 return")
        return value

    @field_validator("note")
    @classmethod
    def strip_note(cls, value):
        return value.strip() if isinstance(value, str) else value
