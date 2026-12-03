terraform {
  backend "gcs" {
    bucket = "qwiklabs-gcp-04-ff60a64007b9-terraform-state"
    prefix = "bq-agent/dev"
  }
}
