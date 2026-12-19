"""Fail closed for document parsing unless the operator explicitly trusts the input.
This is not a sandbox. Downloaded documents are untrusted until reviewed.
"""
def require_trusted(trusted=False):
    if trusted is not True:
        raise ValueError('Document processing disabled for untrusted inputs. Only use --trusted-document for locally reviewed documents in a trusted environment.')
