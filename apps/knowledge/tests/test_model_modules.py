from django.test import SimpleTestCase

import knowledge.models as models_package
from knowledge.models import Embedding as PackageEmbedding
from knowledge.models import Paragraph as PackageParagraph
from knowledge.models.document import Document, DocumentTag, Tag
from knowledge.models.embedding import Embedding, FileSourceType, SearchMode, SourceType, VectorField
from knowledge.models.knowledge import (
    Document as CompatDocument,
    Embedding as CompatEmbedding,
    Knowledge,
    Paragraph as CompatParagraph,
    PublicFileAccess,
)
from knowledge.models.paragraph import Paragraph, ParagraphAsset, Problem, ProblemParagraphMapping, Termbase


class KnowledgeModelModuleTests(SimpleTestCase):
    def test_split_modules_keep_backward_compatible_exports(self):
        self.assertIs(CompatDocument, Document)
        self.assertIs(CompatEmbedding, Embedding)
        self.assertIs(CompatParagraph, Paragraph)
        self.assertIs(PackageEmbedding, Embedding)
        self.assertIs(PackageParagraph, Paragraph)
        self.assertIs(models_package.Knowledge, Knowledge)
        self.assertIs(models_package.PublicFileAccess, PublicFileAccess)
        self.assertIs(models_package.FileSourceType, FileSourceType)
        self.assertIs(models_package.SearchMode, SearchMode)
        self.assertIs(models_package.SourceType, SourceType)
        self.assertIs(models_package.VectorField, VectorField)
        for model in (DocumentTag, Tag, ParagraphAsset, Problem, ProblemParagraphMapping, Termbase):
            self.assertTrue(hasattr(model, "_meta"))
