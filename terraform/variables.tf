variable "subscription_id" {
  description = "Azure subscription ID (set in terraform.tfvars, which is git-ignored)."
  type        = string
}

variable "location" {
  description = "Region for the new resources. Azure for Students limits the allowed regions."
  type        = string
  default     = "swedencentral"
}

variable "prefix" {
  type    = string
  default = "cs345-tf"
}

variable "resource_group_name" {
  type    = string
  default = "cs345-tf-rg"
}

variable "web_app_name" {
  description = "Must be unique across all of Azure."
  type        = string
  default     = "cs345-tf-surendra"
}

variable "plan_sku" {
  description = "F1 is free; use B1 if F1 quota is 0 in the region."
  type        = string
  default     = "F1"
}

variable "shared_resource_group" {
  type    = string
  default = "cs345-speech-rg"
}

variable "speech_name" {
  type    = string
  default = "cs345-speech"
}

variable "speech_region" {
  type    = string
  default = "northcentralus"
}

variable "language_name" {
  type    = string
  default = "cs345-language"
}

variable "search_name" {
  type    = string
  default = "cs345-search-surendra"
}
